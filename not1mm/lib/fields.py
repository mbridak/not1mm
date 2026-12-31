"""The entry window's exchange fields, named the way N1MM names them.

A contest declares the boxes it wants with ``EntryWindowInfo``, N1MM's
name/width pair list; this module builds them, keeps them in step when the
contest changes, and gives the rest of the application a named handle on each
one::

    fields.Exchange1Text.text()

The names and defaults come from N1MM's User Defined Contest ``EntryWindowInfo``
table, so a .udc file can later be turned into the same kind of declaration
without inventing a second vocabulary.  ``column`` is the contact column the
box carries in not1mm; N1MM's name for it is in the comment, and the two differ
only for the callsign (N1MM's ``CallSign``, not1mm's ``Call``).

Which fields exist is the contest's business: the module never adds or hides a
box by itself.  ``EntryWindowInfo`` is the declaration and ``DEFAULT_ENTRY_WINDOW``
is what a contest with an ordinary RST/serial exchange inherits.

One instance is one entry window's worth of boxes.  The class is not tied to
``MainWindow`` or the database, so a second station (SO2R) can own a second
instance later.
"""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont


@dataclass(frozen=True)
class FieldSpec:
    """One kind of entry-window box."""

    name: str  # N1MM's EntryWindowInfo name; also the QLineEdit objectName
    column: str  # the not1mm contact column the box carries
    label: str  # default frame label
    accessible: str = ""  # default screen-reader name
    max_length: int = 0  # 0 = no limit
    width: int = 1  # relative layout width
    space_advances: bool = True  # False: a space is part of the text
    description: str = ""  # default screen-reader description
    # Which translation context the label lives in.  The exchange labels have
    # always used ContestPlugin; the callsign came from main.ui.
    context: str = "ContestPlugin"
    upper: bool = True  # normalize typed text to upper case


# The exchange boxes, exactly N1MM's table.  `column` is not1mm's contact
# column; where N1MM spells it differently the UDC name is in the comment.
_EXCHANGE_SPECS = (
    FieldSpec("SNTText", "SNT", "SNT", "RST Sent", 10, 450),
    FieldSpec("RCVText", "RCV", "RCV", "RST Received", 15, 450),
    FieldSpec("SntNrText", "SentNr", "SentNR", "Sent Number", 5, 625),
    FieldSpec("RcvNrText", "NR", "RcvNR", "Received Number", 5, 625),
    FieldSpec("Exchange1Text", "Exchange1", "Exch", "Exchange", 12, 615),
    FieldSpec("MiscText", "MiscText", "Misc", "Misc", 15, 600),
    FieldSpec("SectText", "Sect", "Sect", "Section", 15, 600),
    FieldSpec("GridSquareText", "GridSquare", "Grid", "Grid Square", 6, 600),
    FieldSpec("NameText", "Name", "Name", "Name", 20, 855, upper=False),
    FieldSpec(
        "CommentText",
        "Comment",
        "Comment",
        "Comment",
        60,
        1695,
        space_advances=False,
        upper=False,
    ),
)
FIELD_SPECS = {spec.name: spec for spec in _EXCHANGE_SPECS}

# The callsign box is not part of EntryWindowInfo: N1MM always shows it.
# N1MM calls the column CallSign; not1mm stores it in Call.
CALLSIGN_SPEC = FieldSpec(
    "CallSignText",
    "Call",
    "Callsign",
    "callsign",
    width=900,
    description="enter callsign here",
    context="MainWindow",
)

# The default declaration: what a contest with an ordinary RST/serial exchange
# shows, in the old window's order.
DEFAULT_ENTRY_WINDOW = (
    "SNTText",
    450,
    "RCVText",
    450,
    "SntNrText",
    625,
    "RcvNrText",
    625,
)


@dataclass
class FieldBox:
    """One box to build: a spec plus this contest's choices for it."""

    spec: FieldSpec
    width: int
    label: str | None = None  # None = the spec's default
    accessible: str | None = None  # None = the spec's default; "" = none


def parse_entry_window_info(info) -> tuple[FieldBox, ...]:
    """N1MM's flat ``(name, width, name, width, ...)`` list as boxes.

    Raises ``ValueError`` for a name that is not an exchange box, a repeated
    name, or an odd-length list -- a typo here would otherwise become a
    silently missing box.
    """
    items = tuple(info)
    if len(items) % 2:
        raise ValueError(
            f"EntryWindowInfo needs name/width pairs, got {len(items)} entries"
        )
    boxes = []
    seen = set()
    for name, width in zip(items[::2], items[1::2]):
        spec = FIELD_SPECS.get(name)
        if spec is None:
            raise ValueError(
                f"EntryWindowInfo: unknown box {name!r}; "
                f"expected one of {', '.join(FIELD_SPECS)}"
            )
        if name in seen:
            raise ValueError(f"EntryWindowInfo: {name} is declared twice")
        seen.add(name)
        try:
            width = int(width)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"EntryWindowInfo: width for {name} is not a number: {width!r}"
            ) from exc
        if width <= 0:
            raise ValueError(f"EntryWindowInfo: width for {name} must be positive")
        boxes.append(FieldBox(spec, width))
    return tuple(boxes)


def binding_contexts(fields, callsign, cw_entry, obj) -> tuple:
    """The binding scopes to try for *obj*, most specific first.

    ``SNTText`` comes before ``Report``, and ``SntNrText`` before ``Other 1``
    and ``Exchange``.  The aggregates are what the dialog has always offered
    and what stored bindings use; the box names are optional additions.  The
    callsign keeps its ``Callsign`` name, not the box name.
    """
    contexts = []
    if obj is callsign:
        contexts.append("Callsign")
    elif obj is cw_entry:
        contexts.append("CW entry")
    else:
        field = fields.field_for_edit(obj)
        if field is not None:
            contexts.append(field.name)
    reports = tuple(
        field.edit for field in fields if field.name in ("SNTText", "RCVText")
    )
    extras = tuple(
        field.edit for field in fields if field.spec.column not in ("SNT", "RCV")
    )
    if obj in reports:
        contexts.append("Report")
    if extras and obj is extras[0]:
        contexts.append("Other 1")
    elif len(extras) > 1 and obj is extras[1]:
        contexts.append("Other 2")
    if obj in extras:
        contexts.append("Exchange")
    return tuple(dict.fromkeys(contexts))


class _EntryLineEdit(QtWidgets.QLineEdit):
    """A line edit whose text() follows the field's forced-case rule."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.upper = True

    def text(self) -> str:
        value = super().text()
        return value.upper() if self.upper else value


class EntryField:
    """One box: a frame holding a label and a line edit."""

    def __init__(self, box: FieldBox, parent: QtWidgets.QWidget, edit_font=None):
        self.box = box
        self.spec = box.spec
        self.name = self.spec.name
        self.user_filled = False
        self._prefilled = False
        self._mismatch = False
        self._upper = self.spec.upper
        self._base_style = (
            "text-transform: uppercase;" if self._upper else "text-transform: none;"
        )
        self.frame = QtWidgets.QFrame(parent)
        self.frame.setObjectName(f"{self.name}Frame")
        layout = QtWidgets.QVBoxLayout(self.frame)
        layout.setObjectName(f"{self.name}Layout")
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QtWidgets.QLabel(self.frame)
        self.label.setObjectName(f"{self.name}Label")
        self.label.setAlignment(
            Qt.AlignmentFlag.AlignBottom
            | Qt.AlignmentFlag.AlignLeading
            | Qt.AlignmentFlag.AlignLeft
        )
        self.edit = _EntryLineEdit(self.frame)
        self.edit.upper = self._upper
        self.edit.setObjectName(self.name)
        self.edit.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # N1MM's max lengths stay metadata, not policy: not1mm's boxes carry
        # longer text than their N1MM names suggest (a 6-character grid in a
        # serial-named box, a free-form exchange), and the old window never
        # truncated.  Enforcing them here silently cut those exchanges.
        if edit_font is not None:
            self.edit.setFont(edit_font)
        if self.spec.description:
            self.edit.setAccessibleDescription(
                QtWidgets.QApplication.translate(
                    self.spec.context, self.spec.description
                )
            )
        self._apply_style()
        self.edit.textEdited.connect(self._edited)
        layout.addWidget(self.label)
        layout.addWidget(self.edit)
        self.set_label(box.label)
        self.set_accessible(box.accessible)

    def set_label(self, text: str | None) -> None:
        """Show *text* above the box; None keeps the default, "" blanks it."""
        if text is None:
            text = self.spec.label
        self.label.setText(QtWidgets.QApplication.translate(self.spec.context, text))

    def set_accessible(self, name: str | None) -> None:
        """Name the line edit for a screen reader.

        An empty name means "leave the box's default", which is what the old
        window did: the report boxes got their names from main.ui, so a
        contest that left those entries empty did not blank them.
        """
        if not name:
            name = self.spec.accessible
        self.edit.setAccessibleName(name)

    def apply_font(self, family: str, label_point: int, edit_point: int) -> None:
        self.label.setFont(QFont(family, label_point, QFont.Weight.Thin))
        self.edit.setFont(QFont(family, edit_point, QFont.Weight.Thin))

    def apply_palette(self, palette) -> None:
        self.edit.setPalette(palette)

    def _apply_style(self) -> None:
        """Apply the box's forced case, keeping the current style as the base."""
        self._base_style = (
            "text-transform: uppercase;" if self._upper else "text-transform: none;"
        )
        self._apply_prefill_style()

    def _apply_prefill_style(self) -> None:
        """Colour a non-user prefill: orange for a disputed exchange, else grey."""
        if self._prefilled and not self.user_filled and self.edit.text().strip():
            colour = "orange" if self._mismatch else "gray"
            self.edit.setStyleSheet(self._base_style + f" color: {colour};")
        else:
            self.edit.setStyleSheet(self._base_style)

    def _edited(self, text: str) -> None:
        """Record whether the operator has taken ownership of this box.

        Empty text is deliberately not owned, so clearing a prefilled value
        makes the box eligible for prefill again.
        """
        current = self.edit.styleSheet()
        if "color: gray;" not in current and "color: orange;" not in current:
            self._base_style = current or self._base_style
        self.user_filled = bool(text.strip())
        self._prefilled = False
        self._mismatch = False
        self._apply_prefill_style()

    def set_prefill(self, text: str, mismatch: bool = False) -> None:
        """Offer *text* to the box unless the operator has filled it."""
        if self.user_filled:
            return
        # A contest may have applied its own style since the last prefill.
        current = self.edit.styleSheet()
        if "color: gray;" not in current and "color: orange;" not in current:
            self._base_style = current or self._base_style
        self.edit.setText(text)
        self._prefilled = bool(str(text).strip())
        self._mismatch = mismatch
        self._apply_prefill_style()

    def set_upper(self, upper: bool = True) -> None:
        self._upper = upper
        self.edit.upper = upper
        self._apply_style()

    def clear(self) -> None:
        self.edit.clear()
        self.user_filled = False
        self._prefilled = False
        self._mismatch = False
        self._apply_prefill_style()

    def reset_prefill(self) -> None:
        """Start a new QSO with no box owned by the operator or prefill."""
        self.user_filled = False
        self._prefilled = False
        self._apply_prefill_style()


class Fields:
    """The entry window's boxes: the callsign, then the contest's exchange."""

    def __init__(
        self, layout: QtWidgets.QBoxLayout, callsign_frame=None, edit_font=None
    ):
        self.layout = layout
        self._boxes: dict[str, EntryField] = {}
        self._key: tuple | None = None
        self._font: tuple | None = None
        self._palette = None
        self._edit_font = edit_font
        self._prefill_keys: set[str] = set()
        self._callsign = self._build_callsign(callsign_frame)
        self.callsign = self._callsign.edit
        self.callsign_label = self._callsign.label
        self.callsign_frame = self._callsign.frame
        # Start with the ordinary four boxes so the window is usable before a
        # contest has been loaded.
        self.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))

    # -- the callsign ------------------------------------------------------
    def _build_callsign(self, placeholder) -> EntryField:
        """Build the callsign box, after main.ui's placeholder.

        main.ui keeps a callsign box so Qt Designer shows the entry row, but it
        is created before everything else and so would come first in the TAB
        cycle.  It is removed here and the real box is built with the other
        fields, which puts the callsign after ``cw_entry`` and before the
        exchange boxes -- exactly the intended cycle, without setTabOrder().
        """
        if placeholder is not None:
            if self._edit_font is None:
                # main.ui is the one place that names the entry font; the old
                # font lived only on those widgets, so carry it over to the
                # boxes built here (otherwise they fall back to the app font).
                old = placeholder.findChild(QtWidgets.QLineEdit, CALLSIGN_SPEC.name)
                if old is not None:
                    self._edit_font = old.font()
            self.layout.removeWidget(placeholder)
            placeholder.setParent(None)
            placeholder.deleteLater()
        field = EntryField(
            FieldBox(CALLSIGN_SPEC, CALLSIGN_SPEC.width),
            self.layout.parentWidget(),
            edit_font=self._edit_font,
        )
        field.set_label(None)
        # A separate label beside "Callsign" shows recalled operator details
        # (Name, Location) without touching the translatable field label.
        info_label = QtWidgets.QLabel(field.frame)
        info_label.setObjectName("CallSignInfoLabel")
        info_label.setText("")
        self.callsign_info_label = info_label
        layout = field.frame.layout()
        layout.removeWidget(field.label)
        header = QtWidgets.QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(0)
        header.addWidget(field.label)
        header.addWidget(info_label)
        header.addStretch(1)
        layout.insertLayout(0, header)
        self.layout.insertWidget(0, field.frame, CALLSIGN_SPEC.width)
        return field

    def set_callsign_info(self, name: str = "", location: str = "") -> None:
        """Show recalled operator name/location beside the Callsign title."""
        label = getattr(self, "callsign_info_label", None)
        if label is None:
            return
        parts = [str(part).strip() for part in (name, location) if str(part).strip()]
        label.setText(f" - {', '.join(parts)}" if parts else "")

    # -- building ----------------------------------------------------------
    def configure(self, boxes) -> bool:
        """Show *boxes*; return True when the widgets themselves were rebuilt.

        Labels and accessible names are updated in place, so a language switch
        keeps what the operator typed.  A different set of boxes (or widths) is
        rebuilt, because the focus chain and the layout have to follow the new
        row.
        """
        boxes = tuple(boxes)
        key = tuple((box.spec.name, box.width) for box in boxes)
        rebuilt = key != self._key
        if rebuilt:
            self._remove_boxes()
            for index, box in enumerate(boxes):
                field = EntryField(
                    box, self.layout.parentWidget(), edit_font=self._edit_font
                )
                self.layout.insertWidget(index + 1, field.frame, box.width)
                self._boxes[field.name] = field
                if self._font is not None:
                    field.apply_font(*self._font)
                if self._palette is not None:
                    field.apply_palette(self._palette)
            self._key = key
        # Re-apply the callsign's own label/name too: a language switch calls
        # this path, and the designer's widgets it came from are gone.
        self._callsign.set_label(None)
        self._callsign.set_accessible(None)
        for box in boxes:
            field = self._boxes[box.spec.name]
            field.box = box
            field.set_label(box.label)
            field.set_accessible(box.accessible)
        return rebuilt

    def _remove_boxes(self) -> None:
        for field in self._boxes.values():
            self.layout.removeWidget(field.frame)
            field.frame.setParent(None)
            field.frame.deleteLater()
        self._boxes = {}

    # -- looking a box up --------------------------------------------------
    def __getattr__(self, name: str) -> QtWidgets.QLineEdit:
        """``fields.Exchange1Text`` is that box's line edit."""
        if name in ("callsign", CALLSIGN_SPEC.name):
            callsign = self.__dict__.get("callsign")
            if callsign is not None:
                return callsign
        boxes = self.__dict__.get("_boxes", {})
        if name in boxes:
            return boxes[name].edit
        raise AttributeError(
            f"{name!r} is not a field here; "
            f"have {', '.join(boxes) if boxes else 'none'}"
        )

    def __iter__(self):
        """Every exchange box, in declaration order."""
        return iter(self._boxes.values())

    def __len__(self) -> int:
        return len(self._boxes)

    def edit(self, name: str, default=None):
        """The line edit for a box name or an old positional name."""
        if name in ("callsign", CALLSIGN_SPEC.name):
            return self.callsign
        field = self._boxes.get(name)
        if field is not None:
            return field.edit
        return default

    def field(self, name: str) -> EntryField | None:
        return self._boxes.get(name)

    def names(self) -> tuple:
        """The exchange boxes, in display order."""
        return tuple(self._boxes)

    def all_names(self) -> tuple:
        """Every exchange box, in display order."""
        return tuple(self._boxes)

    def display_order(self) -> tuple:
        """The callsign then the exchange edits, in display order."""
        return (self.callsign,) + tuple(field.edit for field in self._boxes.values())

    def all_order(self) -> tuple:
        """The callsign then every exchange edit."""
        return self.display_order()

    def index(self, edit) -> int | None:
        """Where *edit* sits in the row (0 = callsign)."""
        try:
            return self.all_order().index(edit)
        except ValueError:
            return None

    def field_for_edit(self, edit) -> EntryField | None:
        for field in self._boxes.values():
            if field.edit is edit:
                return field
        return None

    def last_field(self) -> EntryField | None:
        for field in reversed(self._boxes.values()):
            return field
        return None

    def last_edit(self):
        field = self.last_field()
        return field.edit if field is not None else self.callsign

    def report_edits(self) -> tuple:
        """The sent and received report edits this contest has."""
        return tuple(
            self._boxes[name].edit
            for name in ("SNTText", "RCVText")
            if name in self._boxes
        )

    def by_column(self, column: str) -> EntryField | None:
        for field in self._boxes.values():
            if field.spec.column == column:
                return field
        return None

    def apply_prefill(self, values, mismatched=()) -> None:
        """Offer contact-column or box-name *values* to the matching boxes.

        A column (``SentNr``) fills the box that carries it; a box name
        (``SectText``) fills that box directly, for a contest whose box is
        named after a column the value does not belong in (CQ WW RTTY keeps
        the zone in ``ZN`` but N1MM's zone box is ``Exchange1Text``).
        """
        mismatched = frozenset(mismatched or ())
        values = dict(values or {})
        keys = set(values)
        # Clear a field that a previous prefill managed but the new one does
        # not, unless the operator owns it.  This keeps partial/default maps
        # from leaving stale prefills behind on a callsign change.
        for previous in tuple(self._prefill_keys - keys):
            field = self.field(previous) or self.by_column(previous)
            if field is not None and not field.user_filled:
                field.set_prefill("")
        self._prefill_keys = keys
        for column, value in values.items():
            field = self.field(column) or self.by_column(column)
            if field is not None:
                field.set_prefill(
                    "" if value is None else str(value),
                    mismatch=column in mismatched,
                )

    # -- presentation ------------------------------------------------------
    def apply_font(self, family: str, label_point: int = 13, edit_point: int = 20):
        """Use one font for the call box and every exchange box."""
        self._font = (family, label_point, edit_point)
        self._callsign.apply_font(family, label_point, edit_point)
        for field in self._boxes.values():
            field.apply_font(family, label_point, edit_point)

    def apply_palette(self, palette) -> None:
        self._palette = palette
        self._callsign.apply_palette(palette)
        for field in self._boxes.values():
            field.apply_palette(palette)

    def apply_upper(self) -> None:
        """Restore each field's declared forced-case default."""
        self._callsign.set_upper(CALLSIGN_SPEC.upper)
        for field in self._boxes.values():
            field.set_upper(field.spec.upper)

    def clear_exchange(self) -> None:
        """Clear every exchange box except the two reports."""
        self._prefill_keys.clear()
        for field in self._boxes.values():
            if field.name not in ("SNTText", "RCVText"):
                field.clear()
            else:
                # The new QSO's reports may be set programmatically; they are
                # no longer the previous QSO's operator-owned text.
                field.reset_prefill()
