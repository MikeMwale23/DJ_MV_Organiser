"""Smart Crates: saved filters that always list the songs that match, exported to your DJ apps."""
from __future__ import annotations


from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
    QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QScrollArea, QSpinBox, QSplitter,
    QTableView, QVBoxLayout, QWidget, QFrame,
)

from ...crates import CrateRules, evaluate, export_crate, exports_dir, harmonic_order
from ...djapps import APPS, app_files
from ...harmonic import ALL_CODES, RULES
from ..track_model import TrackFilter, TrackModel
from ..widgets import HeatDelegate, Page, button, label

PRESETS = {
    "Peak time bangers": CrateRules(heat=["red"], sort="bpm"),
    "Warm-up (green, under 118 BPM)": CrateRules(heat=["green"], bpm_max=118, sort="bpm"),
    "Forgotten gems (not played for a year)": CrateRules(played="not_since", played_days=365, heat=["amber", "red"]),
    "Never played": CrateRules(played="never", sort="added"),
    "New this month": CrateRules(added_days=31, sort="added"),
}
SORTS = [("key", "Key, then BPM"), ("bpm", "BPM"), ("heat", "Hottest first"), ("artist", "Artist"),
         ("added", "Newest added"), ("random", "Shuffle")]
PREVIEW_COLS = [("heat", "Heat"), ("key_camelot", "Key"), ("bpm", "BPM"), ("artist", "Artist"), ("title", "Title"),
                ("genre", "Genre"), ("year", "Year")]


class CratesPage(Page):
    def __init__(self, ctx, nav):
        super().__init__("Smart Crates", "A smart crate is a saved filter, like 'house, 120 to 126 BPM, red'. It always "
                         "lists the songs that match right now. Export crates as playlists your DJ app can load; your "
                         "DJ app's own library is never changed.")
        self.ctx, self.nav = ctx, nav
        self.crate_id: int | None = None
        self._loading = False
        self._crates: list[dict] = []
        self._songs: list[dict] = []

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(label("Your crates", "Section"))
        self.crate_list = QListWidget()
        self.crate_list.currentItemChanged.connect(self._crate_chosen)
        ll.addWidget(self.crate_list, 1)
        cr = QHBoxLayout()
        cr.addWidget(button("New", slot=self.new_crate))
        cr.addWidget(button("Delete", slot=self.delete_crate))
        ll.addLayout(cr)
        ll.addWidget(label("Start from an idea", "Muted"))
        self.preset = QComboBox()
        self.preset.addItem("Choose...", "")
        for name in PRESETS:
            self.preset.addItem(name, name)
        self.preset.activated.connect(self._use_preset)
        ll.addWidget(self.preset)
        split.addWidget(left)

        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        nr = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Crate name")
        nr.addWidget(self.name, 1)
        self.save_btn = button("Save crate", "Primary", self.save_crate)
        nr.addWidget(self.save_btn)
        ml.addLayout(nr)

        form_host = QWidget()
        form = QFormLayout(form_host)
        self.genres = QLineEdit()
        self.genres.setPlaceholderText("Any genre, or several separated by commas: House, Deep House")
        form.addRow("Genres", self.genres)
        br = QHBoxLayout()
        self.bpm_min, self.bpm_max = QDoubleSpinBox(), QDoubleSpinBox()
        for sb, t in ((self.bpm_min, "from: any"), (self.bpm_max, "to: any")):
            sb.setRange(0, 250)
            sb.setDecimals(0)
            sb.setSpecialValueText(t)
            br.addWidget(sb)
        form.addRow("BPM", br)
        hr = QHBoxLayout()
        self.heat_boxes = {}
        for k, t in (("green", "Green"), ("amber", "Amber"), ("red", "Red")):
            cb = QCheckBox(t)
            self.heat_boxes[k] = cb
            hr.addWidget(cb)
        hr.addStretch(1)
        form.addRow("Heat (none ticked = any)", hr)
        kr = QHBoxLayout()
        self.key = QComboBox()
        self.key.addItem("Any key", "")
        for c in sorted(ALL_CODES, key=lambda c: (int(c[:-1]), c[-1])):
            self.key.addItem(f"Mixes with {c}", c)
        kr.addWidget(self.key)
        self.key_rules = {}
        for k in ("same", "adjacent", "relative", "diagonal"):
            cb = QCheckBox(RULES[k].split(" (")[0])
            cb.setChecked(k != "diagonal")
            self.key_rules[k] = cb
            kr.addWidget(cb)
        form.addRow("Key", kr)
        self.decade_host = QWidget()
        self.decade_row = QGridLayout(self.decade_host)
        self.decade_row.setContentsMargins(0, 0, 0, 0)
        self.decade_boxes: dict[str, QCheckBox] = {}
        form.addRow("Decades (none = any)", self.decade_host)
        pr = QHBoxLayout()
        self.played = QComboBox()
        for v, t in (("any", "Played or not"), ("never", "Never played"), ("not_since", "Not played for"),
                     ("since", "Played in the last")):
            self.played.addItem(t, v)
        self.played_days = QSpinBox()
        self.played_days.setRange(1, 3650)
        self.played_days.setSuffix(" days")
        self.played_days.setValue(365)
        pr.addWidget(self.played)
        pr.addWidget(self.played_days)
        pr.addStretch(1)
        form.addRow("Play history", pr)
        self.added_days = QSpinBox()
        self.added_days.setRange(0, 3650)
        self.added_days.setSuffix(" days")
        self.added_days.setSpecialValueText("any time")
        form.addRow("Added to the app in the last", self.added_days)
        self.text = QLineEdit()
        self.text.setPlaceholderText("Words in artist, title, album or label")
        form.addRow("Contains", self.text)
        fr = QHBoxLayout()
        self.format_boxes = {}
        for ext in (".mp3", ".flac", ".wav", ".m4a", ".aiff", ".ogg"):
            cb = QCheckBox(ext.lstrip(".").upper())
            self.format_boxes[ext] = cb
            fr.addWidget(cb)
        fr.addStretch(1)
        form.addRow("Formats (none = any)", fr)
        er = QHBoxLayout()
        self.energy = QSpinBox()
        self.energy.setRange(0, 100)
        self.energy.setSpecialValueText("any")
        er.addWidget(self.energy)
        er.addWidget(label("Sort by"))
        self.sort = QComboBox()
        for v, t in SORTS:
            self.sort.addItem(t, v)
        er.addWidget(self.sort)
        er.addWidget(label("At most"))
        self.limit = QSpinBox()
        self.limit.setRange(0, 5000)
        self.limit.setSpecialValueText("no limit")
        er.addWidget(self.limit)
        er.addStretch(1)
        form.addRow("Lowest energy", er)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(form_host)
        sa.setMinimumHeight(260)
        ml.addWidget(sa, 2)

        self.match = label("", "Section")
        ml.addWidget(self.match)
        self.model = TrackModel(columns=PREVIEW_COLS)
        self.proxy = TrackFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setItemDelegateForColumn(0, HeatDelegate(self.table))
        for i, wd in enumerate((96, 46, 56, 170, 230, 120)):
            self.table.setColumnWidth(i, wd)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda idx: self.nav.open_track_info(
            self.model.tracks[self.proxy.mapToSource(idx).row()]["id"]))
        ml.addWidget(self.table, 3)
        split.addWidget(mid)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        g = QGroupBox("Export to")
        gl = QVBoxLayout(g)
        self.app_boxes: dict[str, QCheckBox] = {}
        for app_id, app in APPS.items():
            cb = QCheckBox(app.name)
            cb.setChecked(app_id in ctx.settings.dj_apps_enabled)
            self.app_boxes[app_id] = cb
            gl.addWidget(cb)
        self.mix_order = QCheckBox("Order songs so each mixes into the next")
        self.mix_order.setToolTip("Walks the crate by key and tempo instead of the sort above")
        gl.addWidget(self.mix_order)
        rl.addWidget(g)
        rl.addWidget(button("Export this crate", "Primary", self.export_one))
        rl.addWidget(button("Export all crates", slot=self.export_all))
        rl.addWidget(button("Open exports folder", slot=self._open_exports))
        self.export_note = label("", "Muted", wrap=True)
        rl.addWidget(self.export_note, 1)
        split.addWidget(right)
        split.setSizes([230, 820, 260])
        self.body.addWidget(split, 1)

        self._timer = QTimer(self, singleShot=True, interval=250, timeout=self.preview)
        for w in (self.genres, self.text):
            w.textChanged.connect(self._changed)
        for w in (self.bpm_min, self.bpm_max):
            w.valueChanged.connect(self._changed)
        for w in (self.played_days, self.added_days, self.energy, self.limit):
            w.valueChanged.connect(self._changed)
        for w in (self.key, self.played, self.sort):
            w.currentIndexChanged.connect(self._changed)
        for cb in list(self.heat_boxes.values()) + list(self.key_rules.values()) + list(self.format_boxes.values()):
            cb.toggled.connect(self._changed)
        ctx.library_changed.connect(self.refresh)
        self._loaded = False

    # ---------------------------------------------------------------- rules <-> form
    def rules(self) -> CrateRules:
        return CrateRules(
            genres=[g.strip() for g in self.genres.text().split(",") if g.strip()],
            bpm_min=self.bpm_min.value(), bpm_max=self.bpm_max.value(),
            heat=[k for k, cb in self.heat_boxes.items() if cb.isChecked()],
            key=self.key.currentData() or "",
            key_rules=[k for k, cb in self.key_rules.items() if cb.isChecked()] or ["same"],
            decades=[k for k, cb in self.decade_boxes.items() if cb.isChecked()],
            played=self.played.currentData(), played_days=self.played_days.value(),
            added_days=self.added_days.value(), text=self.text.text().strip(),
            formats=[k for k, cb in self.format_boxes.items() if cb.isChecked()],
            energy_min=float(self.energy.value()), sort=self.sort.currentData(), limit=self.limit.value(),
        )

    def set_rules(self, r: CrateRules) -> None:
        self._loading = True
        self.genres.setText(", ".join(r.genres))
        self.bpm_min.setValue(r.bpm_min or 0)
        self.bpm_max.setValue(r.bpm_max or 0)
        for k, cb in self.heat_boxes.items():
            cb.setChecked(k in r.heat)
        self.key.setCurrentIndex(max(0, self.key.findData(r.key or "")))
        for k, cb in self.key_rules.items():
            cb.setChecked(k in r.key_rules)
        for k, cb in self.decade_boxes.items():
            cb.setChecked(k in r.decades)
        self.played.setCurrentIndex(max(0, self.played.findData(r.played)))
        self.played_days.setValue(r.played_days or 365)
        self.added_days.setValue(r.added_days or 0)
        self.text.setText(r.text)
        for k, cb in self.format_boxes.items():
            cb.setChecked(k in r.formats)
        self.energy.setValue(int(r.energy_min or 0))
        self.sort.setCurrentIndex(max(0, self.sort.findData(r.sort)))
        self.limit.setValue(r.limit or 0)
        self._loading = False
        self.preview()

    def _changed(self, *_a) -> None:
        if not self._loading:
            self._timer.start()

    # ---------------------------------------------------------------- data
    def on_show(self) -> None:
        if not self._loaded:
            self.refresh()

    def refresh(self) -> None:
        self._loaded = True
        tracks = self.ctx.tracks()
        decades = sorted({t["decade"] for t in tracks if t.get("decade")})
        if decades != list(self.decade_boxes):
            ticked = {k for k, cb in self.decade_boxes.items() if cb.isChecked()}
            for cb in self.decade_boxes.values():
                cb.setParent(None)
            self.decade_boxes = {}
            for i, d in enumerate(decades):
                cb = QCheckBox(d)
                cb.setChecked(d in ticked)
                cb.toggled.connect(self._changed)
                self.decade_row.addWidget(cb, i // 6, i % 6)
                self.decade_boxes[d] = cb
        self._fill_crates()
        self.preview()

    def _fill_crates(self, select_id: int | None = None) -> None:
        sel = select_id if select_id is not None else self.crate_id
        self.crate_list.blockSignals(True)
        self.crate_list.clear()
        self._crates = self.ctx.lib.crates()
        for c in self._crates:
            it = QListWidgetItem(c["name"])
            it.setData(Qt.UserRole, c["id"])
            self.crate_list.addItem(it)
            if c["id"] == sel:
                self.crate_list.setCurrentItem(it)
        self.crate_list.blockSignals(False)

    def preview(self) -> None:
        r = self.rules()
        songs = evaluate(r, self.ctx.tracks())
        self._songs = songs
        self.model.set_tracks(songs)
        mins = sum(t.get("duration") or 0 for t in songs) / 60
        self.match.setText(f"{len(songs):,} songs match  ·  about {mins / 60:.1f} hours  ·  {r.describe()}")

    # ---------------------------------------------------------------- crates
    def _crate_chosen(self, item, _prev=None) -> None:
        if item is None:
            return
        cid = item.data(Qt.UserRole)
        c = next((x for x in self._crates if x["id"] == cid), None)
        if not c:
            return
        self.crate_id = cid
        self.name.setText(c["name"])
        self.set_rules(CrateRules.from_json(c["rules"]))

    def new_crate(self) -> None:
        self.crate_id = None
        self.crate_list.clearSelection()
        self.name.clear()
        self.set_rules(CrateRules())
        self.name.setFocus()

    def _use_preset(self, _i) -> None:
        name = self.preset.currentData()
        if name:
            self.crate_id = None
            self.crate_list.clearSelection()
            self.name.setText(name)
            self.set_rules(CrateRules.from_json(PRESETS[name].to_json()))
        self.preset.setCurrentIndex(0)

    def save_crate(self) -> None:
        name = self.name.text().strip()
        if not name:
            name, ok = QInputDialog.getText(self, "Name the crate", "Crate name:")
            if not ok or not name.strip():
                return
            name = name.strip()
            self.name.setText(name)
        clash = next((c for c in self._crates if c["name"].lower() == name.lower() and c["id"] != self.crate_id), None)
        if clash:
            QMessageBox.information(self, "Name taken", f"There's already a crate called '{name}'. Choose another name.")
            return
        self.crate_id = self.ctx.lib.save_crate(name, self.rules().to_json(), self.crate_id)
        self._fill_crates(self.crate_id)
        self.ctx.status.emit(f"Crate '{name}' saved.")

    def delete_crate(self) -> None:
        if self.crate_id is None:
            return
        name = self.name.text()
        if QMessageBox.question(self, "Delete crate?", f"Delete the crate '{name}'? Only the saved filter goes; no "
                                "songs and no exported playlists are touched.") != QMessageBox.Yes:
            return
        self.ctx.lib.delete_crate(self.crate_id)
        self.crate_id = None
        self._fill_crates()
        self.new_crate()

    # ---------------------------------------------------------------- export
    def _apps(self) -> list[str]:
        return [k for k, cb in self.app_boxes.items() if cb.isChecked()]

    def _locations(self) -> dict[str, list[str]]:
        out = {}
        for app_id in self._apps():
            try:
                out[app_id] = app_files(APPS[app_id], self.ctx.settings)
            except Exception:
                out[app_id] = []
        return out

    def _export(self, items: list[tuple[str, list[dict]]]) -> None:
        apps = self._apps()
        if not apps:
            QMessageBox.information(self, "Choose a DJ app", "Tick at least one DJ app to export to.")
            return
        empty = [n for n, s in items if not s]
        items = [(n, s) for n, s in items if s]
        if not items:
            QMessageBox.information(self, "No songs", "No songs match, so there's nothing to export.")
            return
        locs = self._locations()
        files, msgs = [], []
        for name, songs in items:
            if self.mix_order.isChecked():
                songs = harmonic_order(songs, self.ctx.settings.bpm_tolerance)
            rep = export_crate(name, songs, apps, self.ctx.settings, locs)
            files += rep.files
            msgs += [m for m in rep.messages if m not in msgs]
        text = f"Exported {len(items)} crate{'s' if len(items) != 1 else ''} ({len(files)} files).\n\n" + "\n".join(msgs)
        if empty:
            text += f"\n\nSkipped because no songs match: {', '.join(empty)}"
        self.export_note.setText(text)
        QMessageBox.information(self, "Crates exported", text)

    def export_one(self) -> None:
        name = self.name.text().strip() or "Smart crate"
        self._export([(name, list(self._songs))])

    def export_all(self) -> None:
        tracks = self.ctx.tracks()
        items = [(c["name"], evaluate(CrateRules.from_json(c["rules"]), tracks)) for c in self.ctx.lib.crates()]
        if not items:
            QMessageBox.information(self, "No crates saved", "Save a crate first.")
            return
        self._export(items)

    def _open_exports(self) -> None:
        from .settings import open_folder
        open_folder(exports_dir(self.ctx.settings.exports_dir))
