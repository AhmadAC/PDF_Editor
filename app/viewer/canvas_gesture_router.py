# app/viewer/canvas_gesture_router.py
"""PDF_Editor – Mouse gesture routing for canvas interactions (signatures, crop, drag-to-highlight)."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

import fitz
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtWidgets import QApplication

from app.i18n import get_highlight_opacity

if TYPE_CHECKING:
    from app.viewer.canvas_1 import _SelectCanvas
    from app.viewer.canvas_action_menus import CanvasActionMenuBuilder
    from app.viewer.canvas_selection_engine import CanvasSelectionEngine


class CanvasGestureRouter:
    """Coordinates mouse movement, clicks, dragging, signatures, and crop adjustments."""

    def __init__(
        self,
        canvas: _SelectCanvas,
        selection_engine: CanvasSelectionEngine,
        menu_builder: CanvasActionMenuBuilder,
    ):
        self.canvas = canvas
        self.selection_engine = selection_engine
        self.menu_builder = menu_builder

    def get_sig_handle_at(self, pos: QPoint) -> int:
        c = self.canvas
        sig = c._active_sig
        if not sig:
            return c.HANDLE_NONE
        page_idx = sig["page"]
        if not (0 <= page_idx < len(c._entries)):
            return c.HANDLE_NONE
        entry = c._entries[page_idx]
        x_off = c.page_x_offset(entry)
        z = c._zoom
        r = sig["rect"]
        sx0 = x_off + int(round(r.x0 * z))
        sy0 = entry.y_off + int(round(r.y0 * z))
        sx1 = x_off + int(round(r.x1 * z))
        sy1 = entry.y_off + int(round(r.y1 * z))
        hs = 10
        if QRect(sx0 - hs, sy0 - hs, hs * 2, hs * 2).contains(pos):
            return c.HANDLE_TL
        if QRect(sx1 - hs, sy0 - hs, hs * 2, hs * 2).contains(pos):
            return c.HANDLE_TR
        if QRect(sx0 - hs, sy1 - hs, hs * 2, hs * 2).contains(pos):
            return c.HANDLE_BL
        if QRect(sx1 - hs, sy1 - hs, hs * 2, hs * 2).contains(pos):
            return c.HANDLE_BR
        return c.HANDLE_NONE

    def is_pos_inside_active_sig(self, pos: QPoint) -> bool:
        c = self.canvas
        sig = c._active_sig
        if not sig:
            return False
        page_idx = sig["page"]
        if not (0 <= page_idx < len(c._entries)):
            return False
        entry = c._entries[page_idx]
        x_off = c.page_x_offset(entry)
        z = c._zoom
        r = sig["rect"]
        sx0 = x_off + int(round(r.x0 * z))
        sy0 = entry.y_off + int(round(r.y0 * z))
        sx1 = x_off + int(round(r.x1 * z))
        sy1 = entry.y_off + int(round(r.y1 * z))
        return QRect(sx0, sy0, max(1, sx1 - sx0), max(1, sy1 - sy0)).contains(pos)

    def mouse_press(self, e) -> None:
        c = self.canvas
        pos = e.position().toPoint()
        page_idx = c.page_at_y(pos.y())
        c._active_page_idx = page_idx

        # 1. Placing Signature from cursor
        if c._placing_signature:
            if e.button() == Qt.MouseButton.RightButton:
                c.cancel_signature_placement()
                c._suppress_next_context_menu = True
                e.accept()
                return
            if e.button() == Qt.MouseButton.LeftButton:
                if 0 <= page_idx < len(c._entries):
                    entry = c._entries[page_idx]
                    x_off = c.page_x_offset(entry)
                    z = c._zoom
                    px = (pos.x() - x_off) / z
                    py = (pos.y() - entry.y_off) / z
                    pix = c._placing_sig_pixmap
                    aspect = (pix.height() / pix.width()) if pix and pix.width() > 0 else 0.35
                    sig_w = min(180.0, (entry.w / z) * 0.6)
                    sig_h = sig_w * aspect
                    x0 = max(0.0, min(entry.w / z - sig_w, px - sig_w / 2.0))
                    y0 = max(0.0, min(entry.h / z - sig_h, py - sig_h / 2.0))
                    rect = fitz.Rect(x0, y0, x0 + sig_w, y0 + sig_h)
                    c._active_sig = {
                        "page": page_idx,
                        "rect": rect,
                        "path": c._placing_sig_path,
                        "pixmap": c._placing_sig_pixmap,
                        "resizing": False,
                        "moving": False,
                        "handle": c.HANDLE_NONE,
                        "drag_start": pos,
                        "orig_rect": fitz.Rect(rect),
                    }
                    c._placing_signature = False
                    c._placing_sig_path = ""
                    c._sig_cursor_pos = None
                    c.setCursor(Qt.CursorShape.ArrowCursor)
                    c.update()
                e.accept()
                return

        # 2. Interacting with placed Active Signature
        sig = c._active_sig
        if sig is not None:
            handle = self.get_sig_handle_at(pos)
            if handle != c.HANDLE_NONE and e.button() == Qt.MouseButton.LeftButton:
                sig["resizing"] = True
                sig["handle"] = handle
                sig["drag_start"] = pos
                sig["orig_rect"] = fitz.Rect(sig["rect"])
                e.accept()
                return
            if self.is_pos_inside_active_sig(pos) and e.button() == Qt.MouseButton.LeftButton:
                sig["moving"] = True
                sig["drag_start"] = pos
                sig["orig_rect"] = fitz.Rect(sig["rect"])
                e.accept()
                return
            if e.button() == Qt.MouseButton.LeftButton:
                c.commit_active_signature()

        # 3. Direct Draw Highlight (Rectangle) Mode — keep drawing until right-click
        if getattr(c, "_rect_hi_mode", False):
            if e.button() == Qt.MouseButton.RightButton:
                c.set_rect_highlight_mode(False)
                c._suppress_next_context_menu = True
                e.accept()
                return
            if e.button() == Qt.MouseButton.LeftButton:
                c.setFocus()
                c._rect_hi_drag_start = pos
                c._rect_hi_drag_cur = pos
                entry_dbg = c._entries[page_idx] if 0 <= page_idx < len(c._entries) else None
                x_off_dbg = c.page_x_offset(entry_dbg) if entry_dbg else 0
                y_off_dbg = entry_dbg.y_off if entry_dbg else 0
                z_dbg = c._zoom or 1.0
                print(
                    f"[DEBUG HighlightRect:Viewer] PRESS pos=({pos.x()}, {pos.y()}) "
                    f"page_idx={page_idx} zoom={z_dbg:.4f} "
                    f"entry=(x_off={x_off_dbg}, y_off={y_off_dbg}, "
                    f"w={entry_dbg.w if entry_dbg else None}, h={entry_dbg.h if entry_dbg else None}) "
                    f"pdf_pt=({(pos.x() - x_off_dbg) / z_dbg:.2f}, {(pos.y() - y_off_dbg) / z_dbg:.2f})",
                    flush=True,
                )
                c.update()
                e.accept()
                return

        # 4. Crop mode
        if c._crop_mode and e.button() == Qt.MouseButton.LeftButton:
            c.setFocus()
            c._crop_active_page = page_idx
            c._crop_drag_start = pos
            c._crop_drag_cur = pos
            c.update()
            e.accept()
            return

        # 5. Standard text selection
        if e.button() == Qt.MouseButton.LeftButton:
            c.setFocus()
            self.selection_engine.clear_selection()
            c.text_copied.emit("")
            c._drag_start = pos
            c._drag_end = None
            self.selection_engine.is_dragging_text = False
            c.update()
            e.accept()

    def mouse_move(self, e) -> None:
        c = self.canvas
        pos = e.position().toPoint()

        if c._placing_signature:
            c._sig_cursor_pos = pos
            c.update()
            e.accept()
            return

        sig = c._active_sig
        if sig is not None:
            z = c._zoom
            orig = sig.get("orig_rect")
            start = sig.get("drag_start", pos)
            page_idx = sig["page"]
            entry = c._entries[page_idx] if 0 <= page_idx < len(c._entries) else None
            max_w = entry.w / z if entry else 1000.0
            max_h = entry.h / z if entry else 1000.0

            if sig.get("resizing") and orig:
                dx = (pos.x() - start.x()) / z
                dy = (pos.y() - start.y()) / z
                handle = sig.get("handle", c.HANDLE_NONE)
                r = fitz.Rect(orig)
                min_s = 20.0

                if handle == c.HANDLE_BR:
                    r.x1 = max(r.x0 + min_s, min(max_w, orig.x1 + dx))
                    r.y1 = max(r.y0 + min_s, min(max_h, orig.y1 + dy))
                elif handle == c.HANDLE_BL:
                    r.x0 = min(r.x1 - min_s, max(0.0, orig.x0 + dx))
                    r.y1 = max(r.y0 + min_s, min(max_h, orig.y1 + dy))
                elif handle == c.HANDLE_TR:
                    r.x1 = max(r.x0 + min_s, min(max_w, orig.x1 + dx))
                    r.y0 = min(r.y1 - min_s, max(0.0, orig.y0 + dy))
                elif handle == c.HANDLE_TL:
                    r.x0 = min(r.x1 - min_s, max(0.0, orig.x0 + dx))
                    r.y0 = min(r.y1 - min_s, max(0.0, orig.y0 + dy))

                sig["rect"] = r
                c.update()
                e.accept()
                return

            if sig.get("moving") and orig:
                dx = (pos.x() - start.x()) / z
                dy = (pos.y() - start.y()) / z
                w = orig.width
                h = orig.height
                new_x0 = max(0.0, min(max_w - w, orig.x0 + dx))
                new_y0 = max(0.0, min(max_h - h, orig.y0 + dy))
                sig["rect"] = fitz.Rect(new_x0, new_y0, new_x0 + w, new_y0 + h)
                c.update()
                e.accept()
                return

            h_id = self.get_sig_handle_at(pos)
            if h_id in (c.HANDLE_TL, c.HANDLE_BR):
                c.setCursor(Qt.CursorShape.SizeFDiagCursor)
                return
            if h_id in (c.HANDLE_TR, c.HANDLE_BL):
                c.setCursor(Qt.CursorShape.SizeBDiagCursor)
                return
            if self.is_pos_inside_active_sig(pos):
                c.setCursor(Qt.CursorShape.SizeAllCursor)
                return
            c.setCursor(Qt.CursorShape.ArrowCursor)

        if getattr(c, "_rect_hi_mode", False) and getattr(c, "_rect_hi_drag_start", None):
            c._rect_hi_drag_cur = pos
            drag_rf = QRectF(QPointF(c._rect_hi_drag_start), QPointF(pos)).normalized()
            p_idx = c.page_at_y(int(drag_rf.center().y()))
            entry_dbg = c._entries[p_idx] if 0 <= p_idx < len(c._entries) else None
            x_off_dbg = c.page_x_offset(entry_dbg) if entry_dbg else 0
            y_off_dbg = entry_dbg.y_off if entry_dbg else 0
            z_dbg = c._zoom or 1.0
            print(
                f"[DEBUG HighlightRect:Viewer] MOVE start=({c._rect_hi_drag_start.x()}, {c._rect_hi_drag_start.y()}) "
                f"cur=({pos.x()}, {pos.y()}) "
                f"screen_rect=({drag_rf.left():.1f}, {drag_rf.top():.1f}, {drag_rf.right():.1f}, {drag_rf.bottom():.1f}) "
                f"page_idx={p_idx} zoom={z_dbg:.4f} "
                f"local_pdf=({(drag_rf.left() - x_off_dbg) / z_dbg:.2f}, {(drag_rf.top() - y_off_dbg) / z_dbg:.2f}, "
                f"{(drag_rf.right() - x_off_dbg) / z_dbg:.2f}, {(drag_rf.bottom() - y_off_dbg) / z_dbg:.2f})",
                flush=True,
            )
            c.update()
            e.accept()
            return

        if c._crop_mode and c._crop_drag_start:
            c._crop_drag_cur = pos
            c.update()
            e.accept()
            return

        if c._drag_start and (e.buttons() & Qt.MouseButton.LeftButton):
            if not self.selection_engine.is_dragging_text:
                dx = pos.x() - c._drag_start.x()
                dy = pos.y() - c._drag_start.y()
                if abs(dx) >= 3 or abs(dy) >= 3:
                    self.selection_engine.is_dragging_text = True
            if self.selection_engine.is_dragging_text:
                c._drag_end = pos
                self.selection_engine.compute_selection()
                c.update()
                e.accept()

    def mouse_double_click(self, e) -> None:
        c = self.canvas
        if c._active_sig is not None and e.button() == Qt.MouseButton.LeftButton:
            c.commit_active_signature()
            e.accept()
            return
        if c._crop_mode and e.button() == Qt.MouseButton.LeftButton:
            c.crop_applied.emit()
            e.accept()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            page_idx = c.page_at_y(pos.y())
            c._active_page_idx = page_idx
            if self.selection_engine.select_word_at(page_idx, pos):
                e.accept()

    def mouse_release(self, e) -> None:
        c = self.canvas

        sig = c._active_sig
        if sig is not None:
            if sig.get("resizing") or sig.get("moving"):
                sig["resizing"] = False
                sig["moving"] = False
                sig["handle"] = c.HANDLE_NONE
                c.update()
                e.accept()
                return

        # Direct Draw Highlight (Rectangle) committing to PDF and staying active until right-click
        if getattr(c, "_rect_hi_mode", False) and getattr(c, "_rect_hi_drag_start", None):
            if e.button() != Qt.MouseButton.LeftButton:
                e.accept()
                return
            start = c._rect_hi_drag_start
            end = e.position().toPoint()
            hi_color = getattr(c, "_rect_hi_color", (1.0, 1.0, 0.0))
            hi_opacity = max(0.05, min(1.0, float(getattr(c, "_rect_hi_opacity", get_highlight_opacity()))))
            c._rect_hi_drag_start = None
            c._rect_hi_drag_cur = None

            if (abs(end.x() - start.x()) >= 1 or abs(end.y() - start.y()) >= 1) and c._doc and c._path:
                drag_rf = QRectF(QPointF(start), QPointF(end)).normalized()
                if drag_rf.width() < 1.0:
                    drag_rf.setWidth(1.0)
                if drag_rf.height() < 1.0:
                    drag_rf.setHeight(1.0)

                z = c._zoom or 1.0
                hits: list[tuple[int, Any, QRectF, int, float, float, float, float]] = []
                for p_idx, entry in enumerate(c._entries):
                    x_off = c.page_x_offset(entry)
                    page_screen_rf = QRectF(float(x_off), float(entry.y_off), float(entry.w), float(entry.h))
                    inter = drag_rf.intersected(page_screen_rf)
                    if inter.isEmpty() or inter.width() <= 0.0 or inter.height() <= 0.0:
                        continue
                    pw_pt = entry.w / z
                    ph_pt = entry.h / z
                    rx0 = max(0.0, min(pw_pt, (inter.left() - x_off) / z))
                    ry0 = max(0.0, min(ph_pt, (inter.top() - entry.y_off) / z))
                    rx1 = max(0.0, min(pw_pt, (inter.right() - x_off) / z))
                    ry1 = max(0.0, min(ph_pt, (inter.bottom() - entry.y_off) / z))
                    if rx1 <= rx0:
                        rx1 = min(pw_pt, rx0 + 1.0 / z)
                        if rx1 <= rx0:
                            rx0 = max(0.0, rx1 - 1.0 / z)
                    if ry1 <= ry0:
                        ry1 = min(ph_pt, ry0 + 1.0 / z)
                        if ry1 <= ry0:
                            ry0 = max(0.0, ry1 - 1.0 / z)
                    if rx1 > rx0 and ry1 > ry0:
                        hits.append((p_idx, entry, inter, x_off, rx0, ry0, rx1, ry1))

                print(
                    f"[DEBUG HighlightRect:Viewer] RELEASE start=({start.x()}, {start.y()}) end=({end.x()}, {end.y()}) "
                    f"drag_rf=({drag_rf.left():.1f}, {drag_rf.top():.1f}, {drag_rf.right():.1f}, {drag_rf.bottom():.1f}) "
                    f"zoom={z:.4f} matched_pages={[h[0] for h in hits]}",
                    flush=True,
                )

                if hits:
                    try:
                        doc = fitz.open(c._path)
                        if c._password and doc.needs_pass:
                            doc.authenticate(c._password)
                        col = (
                            tuple(float(x) for x in hi_color[:3])
                            if isinstance(hi_color, (list, tuple)) and len(hi_color) >= 3
                            else (1.0, 1.0, 0.0)
                        )
                        first_view_p = hits[0][0]
                        for p_idx, entry, inter, x_off, rx0, ry0, rx1, ry1 in hits:
                            src_idx = getattr(entry, "src_page", p_idx)
                            if not (0 <= src_idx < doc.page_count):
                                continue
                            page = doc[src_idx]
                            crop = c._page_crops.get(src_idx)
                            user_rot = c._page_rotations.get(src_idx, 0) % 360
                            orig_crop = page.cropbox
                            orig_rot = page.rotation
                            try:
                                if crop:
                                    cr = fitz.Rect(crop) & page.mediabox
                                    if not cr.is_empty and cr.width >= 10 and cr.height >= 10:
                                        page.set_cropbox(cr)
                                if user_rot:
                                    page.set_rotation((orig_rot + user_rot) % 360)

                                inv_trans = ~page.transformation_matrix
                                tl_pt = fitz.Point(rx0, ry0) * inv_trans
                                br_pt = fitz.Point(rx1, ry1) * inv_trans
                                draw_rect = fitz.Rect(tl_pt, br_pt).normalize()

                                shape = page.new_shape()
                                shape.draw_rect(draw_rect)
                                shape.finish(color=None, fill=col, fill_opacity=hi_opacity, stroke_opacity=0.0)
                                shape.commit(overlay=True)

                                reprojected_vis = (draw_rect * page.transformation_matrix).normalize()
                                print(
                                    f"[DEBUG HighlightRect:Viewer] COMMIT page_idx={p_idx} src_page={src_idx} "
                                    f"entry=(x_off={x_off}, y_off={entry.y_off}, w={entry.w}, h={entry.h}) "
                                    f"inter=({inter.left():.1f}, {inter.top():.1f}, {inter.right():.1f}, {inter.bottom():.1f}) "
                                    f"local_pdf=({rx0:.2f}, {ry0:.2f}, {rx1:.2f}, {ry1:.2f}) "
                                    f"page_rot={page.rotation} (orig={orig_rot}, user={user_rot}) "
                                    f"page_rect={page.rect} cropbox={page.cropbox} mediabox={page.mediabox} "
                                    f"inv_trans={inv_trans} -> final_draw_rect={draw_rect} "
                                    f"reprojected_vis={reprojected_vis} color={col} opacity={hi_opacity}",
                                    flush=True,
                                )
                                try:
                                    committed_drawings = page.get_drawings() or []
                                    if committed_drawings:
                                        last_d = committed_drawings[-1]
                                        d_raw = fitz.Rect(last_d["rect"])
                                        d_vis = (d_raw * page.transformation_matrix).normalize()
                                        print(
                                            f"[DEBUG HighlightRect:Viewer] VERIFIED_DRAWING raw_rect={d_raw} "
                                            f"visual_rect={d_vis} fill={last_d.get('fill')} "
                                            f"fill_opacity={last_d.get('fill_opacity')}",
                                            flush=True,
                                        )
                                except Exception as dbg_exc:
                                    print(f"[DEBUG HighlightRect:Viewer] VERIFY_ERR: {dbg_exc}", flush=True)
                            finally:
                                if user_rot:
                                    page.set_rotation(orig_rot)
                                if crop:
                                    page.set_cropbox(orig_crop)

                        parent = c.parentWidget()
                        while parent and not hasattr(parent, "_save_and_reload"):
                            parent = parent.parentWidget()
                        if parent and hasattr(parent, "_save_and_reload"):
                            parent._save_and_reload(doc, target_page=first_view_p)
                    except Exception as exc:
                        print(f"[DEBUG HighlightRect:Viewer] ERROR: {exc}", flush=True)
            c.update()
            e.accept()
            return

        if c._crop_mode and c._crop_drag_start:
            start = c._crop_drag_start
            end = e.position().toPoint()
            page_idx = c._crop_active_page
            c._crop_drag_start = None
            c._crop_drag_cur = None
            if (abs(end.x() - start.x()) > 5 and abs(end.y() - start.y()) > 5
                    and 0 <= page_idx < len(c._entries)):
                entry = c._entries[page_idx]
                x_off = c.page_x_offset(entry)
                z = c._zoom
                p_x0 = max(0.0, min(start.x() - x_off, end.x() - x_off) / z)
                p_y0 = max(0.0, min(start.y() - entry.y_off, end.y() - entry.y_off) / z)
                p_x1 = min(entry.w / z, max(start.x() - x_off, end.x() - x_off) / z)
                p_y1 = min(entry.h / z, max(start.y() - entry.y_off, end.y() - entry.y_off) / z)
                pw = entry.w / z
                ph = entry.h / z
                c.crop_selected.emit(page_idx, (p_x0, p_y0, p_x1, p_y1, pw, ph))
            c.update()
            e.accept()
            return

        if e.button() != Qt.MouseButton.LeftButton or not c._drag_start:
            return

        drag_start = c._drag_start
        pos = e.position().toPoint()
        was_dragging = self.selection_engine.is_dragging_text
        c._drag_start = None
        c._drag_end = None
        self.selection_engine.is_dragging_text = False

        if was_dragging:
            c._drag_end = pos
            c._drag_start = drag_start
            self.selection_engine.compute_selection()
            c._drag_start = None
            c._drag_end = None
            if c._sel_text:
                QApplication.clipboard().setText(c._sel_text)
                c.text_copied.emit(c._sel_text)
            c.update()
            e.accept()
            return

        hit = self.menu_builder.note_icon_at(pos)
        if hit is not None:
            c._open_note = None if c._open_note == hit else hit
            c.update()
            e.accept()
            return

        if c._open_note is not None:
            c._open_note = None
            c.update()

        self.selection_engine.clear_selection()
        c.text_copied.emit("")
        c.update()
        e.accept()