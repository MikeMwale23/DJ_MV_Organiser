"""Edit tags dialog (one song or many) and the shared 'write these tag edits' runner."""
from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLineEdit, QMessageBox, QVBoxLayout, QWidget,
)

from ..tagedit import apply_tag_edits
from ..tags import EDITABLE_FIELDS, current_values
from .widgets import label

FIELD_LABELS = {"title": "Title", "artist": "Artist", "album": "Album", "albumartist": "Album artist",
                "genre": "Genre", "year": "Year", "track_no": "Track number", "label": "Record label",
                "comment": "Comment", "bpm": "BPM", "key": "Key"}


class TagDialog(QDialog):
    """For one song every field is shown filled in. For many songs, tick the fields to change; a
    field left blank and ticked removes that tag."""

    def __init__(self, tracks: list[dict], parent=None):
        super().__init__(parent)
        self.tracks = tracks
        many = len(tracks) > 1
        self.setWindowTitle(f"Edit tags on {len(tracks):,} songs" if many else "Edit tags")
        self.resize(560, 520)
        lay = QVBoxLayout(self)
        if many:
            lay.addWidget(label("Tick each field you want to change. The value goes into every chosen song. "
                                "A ticked field left empty removes that tag.", "Hint", wrap=True))
        else:
            lay.addWidget(label(os.path.basename(tracks[0]["path"]), "Section"))
        form = QFormLayout()
        self.edits: dict[str, QLineEdit] = {}
        self.ticks: dict[str, QCheckBox] = {}
        cur = current_values(tracks[0])
        for f in EDITABLE_FIELDS:
            e = QLineEdit()
            if not many:
                v = cur.get(f)
                e.setText("" if v is None else (f"{v:g}" if isinstance(v, float) else str(v)))
            else:
                vals = {current_values(t).get(f) for t in tracks}
                if len(vals) == 1:
                    v = vals.pop()
                    e.setText("" if v is None else str(v))
                else:
                    e.setPlaceholderText("(different in each song)")
            if f == "key":
                e.setToolTip("For example Am, F#m, Eb or 8A")
            if many:
                row = QWidget()
                rl = QHBoxLayout(row)
                rl.setContentsMargins(0, 0, 0, 0)
                cb = QCheckBox()
                e.textEdited.connect(lambda _t, c=cb: c.setChecked(True))
                rl.addWidget(cb)
                rl.addWidget(e, 1)
                self.ticks[f] = cb
                form.addRow(FIELD_LABELS[f], row)
            else:
                form.addRow(FIELD_LABELS[f], e)
            self.edits[f] = e
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Review and save...")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.result_edits: dict[int, dict] = {}

    @staticmethod
    def _value(field: str, text: str):
        text = text.strip()
        if not text:
            return None
        if field in ("year", "track_no"):
            if not text.isdigit():
                raise ValueError(f"{FIELD_LABELS[field]} must be a number")
            return int(text)
        if field == "bpm":
            try:
                v = float(text.replace(",", "."))
            except ValueError:
                raise ValueError("BPM must be a number, like 124 or 124.5") from None
            if not 30 <= v <= 300:
                raise ValueError("BPM should be between 30 and 300")
            return v
        if field == "key":
            from ..audio.keydetect import parse_key

            if not parse_key(text):
                raise ValueError("Key wasn't understood. Use a name like Am, F#m, Eb or a Camelot code like 8A")
        return text

    def _ok(self) -> None:
        try:
            if len(self.tracks) == 1:
                cur = current_values(self.tracks[0])
                want = {f: self._value(f, e.text()) for f, e in self.edits.items()}
                fields = {f: v for f, v in want.items() if str(v or "") != str(cur.get(f) or "")
                          and not (f == "bpm" and v and cur.get(f) and abs(float(v) - float(cur[f])) < 0.05)}
            else:
                fields = {f: self._value(f, self.edits[f].text()) for f, cb in self.ticks.items() if cb.isChecked()}
        except ValueError as e:
            QMessageBox.warning(self, "Please check", str(e))
            return
        if not fields:
            QMessageBox.information(self, "Nothing changed", "None of the fields were changed.")
            return
        lines = [f"{FIELD_LABELS[f]}: {'(remove)' if v is None else v}" for f, v in fields.items()]
        n = len(self.tracks)
        if QMessageBox.question(self, "Save tags?",
                                f"Write these tags into {n:,} music file{'s' if n != 1 else ''}?\n\n"
                                + "\n".join(lines) + "\n\nYou can undo this from History.") != QMessageBox.Yes:
            return
        self.result_edits = {t["id"]: dict(fields) for t in self.tracks}
        self.accept()


def run_tag_edits(page, edits: dict[int, dict], kind: str, description: str, done_text: str,
                  progress_bar=None, on_done=None) -> bool:
    """Start writing tag edits on the page's JobRunner, with the shared busy lock and a summary at the end."""
    ctx = page.ctx
    if not edits:
        return False
    if not ctx.begin("Writing tags"):
        QMessageBox.information(page, "Please wait", f"Something else is running: {ctx.busy_text()}.")
        return False
    lib = ctx.lib
    if progress_bar is not None:
        progress_bar.setRange(0, len(edits))
        progress_bar.setValue(0)
        progress_bar.show()

    def finish(res):
        ctx.end("Writing tags")
        if progress_bar is not None:
            progress_bar.hide()
        msg = done_text.format(n=res.changed)
        if res.unchanged:
            msg += f" {res.unchanged:,} already had these values."
        if res.failed:
            msg += (f"\n\n{res.failed:,} couldn't be changed (the file may be read-only, open in another program, "
                    "or a format that can't hold this tag):\n")
            msg += "\n".join(f"  {os.path.basename(p)}: {e}" for p, e in res.errors[:8])
        QMessageBox.information(page, "Tags saved", msg)
        ctx.status.emit(msg.splitlines()[0])
        ctx.invalidate()
        if on_done:
            on_done(res)

    def failed(err):
        ctx.end("Writing tags")
        if progress_bar is not None:
            progress_bar.hide()
        QMessageBox.warning(page, "Something went wrong", err)

    page.runner.start(
        lambda progress, stop: apply_tag_edits(lib, edits, kind, description, progress, stop),
        (lambda a: progress_bar.setValue(a[0])) if progress_bar is not None else None, finish, failed)
    return True
