# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""What a new SolidWorks file must bring before it gets a part and a document."""

from chatnext_plm.cad.logic import file_names
from chatnext_plm.cad.logic.problem import Problem, _

LONGEST = 140  # the length of a Data field


def clean(sent):
    """Return (entries, problems). The entries can be used only when there is no problem."""
    entries, problems, seen = [], [], set()
    for values in sent:
        try:
            name = _cad_name(values.get("file_name"))
        except file_names.FileNameError as e:
            problems.append(Problem("{0}: {1}", _shown(values.get("file_name")), e.problem))
            continue
        if file_names.key(name) in seen:
            problems.append(Problem(_("{0} is listed twice."), name))
            continue
        seen.add(file_names.key(name))
        entry, found = _entry(name, values)
        entries.append(entry)
        problems += found
    return entries, problems


def models_first(entries):
    """A drawing links to the parts of its models, so these must exist before it."""
    return sorted(entries, key=lambda entry: entry["cad_type"] == "Drawing")


def part_title(title, configuration):
    if configuration["is_default"]:
        return title
    ending = " ({})".format(configuration["configuration"])[:LONGEST]
    return title[:LONGEST - len(ending)] + ending


def missing(known, sent):
    """The configurations that were sent and that the file does not have yet."""
    names = {_field(row, "configuration").lower() for row in known}
    return [row for row in sent if row["configuration"].lower() not in names]


def changed_items(name, known, sent):
    """An assembly already counts on the Item of a library part, so it cannot change here."""
    items = {_field(row, "configuration").lower(): _field(row, "item") for row in known}
    return [
        Problem(_("{0}, configuration {1}, already stands for Item {2}."), name, row["configuration"],
                items[row["configuration"].lower()])
        for row in sent
        if items.get(row["configuration"].lower(), row["item"]) != row["item"]
    ]


def _entry(name, values):
    cad_type, title = file_names.cad_type(name), values.get("title")
    title = title.strip() if isinstance(title, str) else ""
    entry = {
        "file_name": name,
        "cad_type": cad_type,
        "title": (title or name.rpartition(".")[0])[:LONGEST],
        "is_library": int(bool(values.get("is_library"))),
        "models": [],
        "configurations": [],
    }
    if cad_type != "Drawing":
        entry["configurations"], problem = _configurations(name, values, entry["is_library"])
    elif entry["is_library"]:
        problem = Problem(_("{0} is a drawing and cannot be a library part."), name)
    else:
        entry["models"], problem = _models(name, values.get("models"))
    return entry, [problem] if problem else []


def _models(name, sent):
    try:
        models = [_cad_name(model) for model in sent] if isinstance(sent, list) else None
    except file_names.FileNameError:
        models = None
    if models is None or any(file_names.cad_type(model) == "Drawing" for model in models):
        return [], Problem(_("{0} must list the parts and assemblies it shows."), name)
    return models, None


def _configurations(name, values, is_library):
    sent = values.get("configurations")
    if not isinstance(sent, list) or not sent or not all(_is_configuration(row) for row in sent):
        return [], Problem(_("{0} must list its configurations."), name)
    names = [row["configuration"].strip() for row in sent]
    if len({each.lower() for each in names}) < len(names):
        return [], Problem(_("{0} lists a configuration twice."), name)
    if len(sent) > 1 and sum(bool(row.get("is_default")) for row in sent) != 1:
        return [], Problem(_("{0} needs one default configuration."), name)
    rows = []
    for configuration, row in zip(names, sent, strict=True):
        if is_library != bool(row.get("item")):
            wrong = (_("{0}, configuration {1}, needs an Item, because it is a library part."),
                     _("{0}, configuration {1}, names an Item, but it is not a library part."))
            return [], Problem(wrong[0 if is_library else 1], name, configuration)
        is_default = int(len(sent) == 1 or bool(row.get("is_default")))
        rows.append({"configuration": configuration, "is_default": is_default, "item": row.get("item"),
                     "own_part": int(not is_library and bool(is_default or row.get("own_part")))})
    return rows, None


def _field(row, name):
    """Read a plain input mapping or a Frappe child row."""
    return row.get(name) if isinstance(row, dict) else getattr(row, name)


def _is_configuration(row):
    if not isinstance(row, dict) or not isinstance(row.get("item"), (str, type(None))):
        return False
    name = row.get("configuration")
    return isinstance(name, str) and 0 < len(name.strip()) <= LONGEST


def _cad_name(sent):
    name = file_names.clean(sent)
    if not file_names.cad_type(name):
        raise file_names.FileNameError(_("Only SolidWorks files get a part or a document."))
    return name


def _shown(sent):
    return sent[:LONGEST] if isinstance(sent, str) else "?"
