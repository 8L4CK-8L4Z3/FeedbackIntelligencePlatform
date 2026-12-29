"""Bounded, data-only CSV/XLSX parsing and matching French templates."""

import csv
import io
import re
import unicodedata
from pathlib import Path
from zipfile import ZipFile

from django.core.exceptions import ValidationError
from django.http import HttpResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

HEADERS = {
    "comptes": ["Identifiant", "Prénom", "Nom", "Email", "Département", "Matricule", "Rôle"],
    "suggestions": ["Titre", "Description", "Thème", "Auteur", "Anonyme"],
}
MAX_ROWS = 100
MAX_SIZE = 2 * 1024 * 1024
MAX_COLS = 24


def key(value):
    text = unicodedata.normalize("NFKD", str(value).casefold())
    return re.sub(r"[^a-z0-9]", "", text)


ALIASES = {
    "username": "identifiant",
    "firstname": "prenom",
    "lastname": "nom",
    "department": "departement",
    "employeecode": "matricule",
    "titreoriginal": "titre",
    "originaltitle": "titre",
    "title": "titre",
    "descriptionoriginale": "description",
    "originaldescription": "description",
    "author": "auteur",
    "isanonymous": "anonyme",
}
# These report fields must never be imported as votes, workflow or AI data.
REPORT_FIELDS = {
    key(x)
    for x in (
        "ID",
        "Date",
        "Date de soumission",
        "Statut",
        "Sentiment",
        "Confiance IA",
        "Votes",
        "Score de priorité",
        "Score priorité",
        "Niveau de priorité",
        "Niveau priorité",
        "Groupe intelligent",
        "Groupe",
        "Mots-clés",
        "Étudiée le",
        "Retenue le",
        "Réalisée le",
    )
}


def template_response(kind, fmt, sample):
    headers = HEADERS[kind]
    if fmt == "csv":
        buf = io.StringIO()
        csv.writer(buf, delimiter=";").writerows([headers, sample])
        content = buf.getvalue().encode("utf-8-sig")
        mime = "text/csv; charset=utf-8"
    else:
        book = Workbook()
        sheet = book.active
        sheet.title = kind.capitalize()
        sheet.append(headers)
        sheet.append(sample)
        for i, cell in enumerate(sheet[1], 1):
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="2563EB")
            sheet.column_dimensions[get_column_letter(i)].width = min(
                55, max(18, len(str(sample[i - 1])) + 3)
            )
        sheet.freeze_panes = "A2"
        stream = io.BytesIO()
        book.save(stream)
        content = stream.getvalue()
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    response = HttpResponse(content, content_type=mime)
    response["Content-Disposition"] = f'attachment; filename="modele-{kind}.{fmt}"'
    return response


def excel_rows(upload, kind):
    with ZipFile(upload) as archive:
        entries = archive.infolist()
        if len(entries) > 300 or sum(e.file_size for e in entries) > 12 * 1024 * 1024:
            raise ValidationError("Classeur trop volumineux après décompression.")
        for entry in entries:
            if entry.filename.lower().endswith("vbaproject.bin"):
                raise ValidationError("Les macros sont interdites.")
            if entry.filename.endswith((".xml", ".rels")) and b"<!DOCTYPE" in archive.read(
                entry
            ).replace(b"\0", b""):
                raise ValidationError("Structure XML non autorisée.")
    upload.seek(0)
    book = load_workbook(upload, read_only=True, data_only=False, keep_links=False)
    try:
        name = "Suggestions filtrées" if kind == "suggestions" else "Comptes"
        sheet = book[name] if name in book.sheetnames else book.worksheets[0]
        sheet.reset_dimensions()
        for n, row in enumerate(sheet.iter_rows(), 1):
            if n > MAX_ROWS + 1 or len(row) > MAX_COLS:
                raise ValidationError("Limite de 100 lignes de données et 24 colonnes.")
            if any(c.data_type in ("f", "e") for c in row):
                raise ValidationError(
                    f"Ligne {n} : remplacez les formules ou erreurs par leurs valeurs."
                )
            yield [c.value for c in row]
    finally:
        book.close()


def read_file(upload, kind):
    if not upload or not upload.size or upload.size > MAX_SIZE:
        raise ValidationError("Sélectionnez un fichier non vide de 2 Mo maximum.")
    suffix = Path(upload.name).suffix.lower()
    try:
        if suffix == ".csv":
            text = upload.read().decode("utf-8-sig")
            first = text.splitlines()[0]
            delim = max((";", ",", "\t"), key=first.count)
            rows = csv.reader(io.StringIO(text, newline=""), delimiter=delim, strict=True)
        elif suffix == ".xlsx":
            rows = excel_rows(upload, kind)
        else:
            raise ValidationError("Formats acceptés : CSV UTF-8 et Excel .xlsx.")
        raw = next(rows)
        if len(raw) > MAX_COLS:
            raise ValidationError("Trop de colonnes.")
        headers = [ALIASES.get(key(h), key(h)) if h is not None else "" for h in raw]
        valid = {key(h) for h in HEADERS[kind]}
        if kind == "suggestions":
            valid |= REPORT_FIELDS
        if not headers or len(set(headers)) != len(headers) or set(headers) - valid:
            raise ValidationError(
                "Colonne vide, inconnue ou répétée. Utilisez le modèle correspondant."
            )
        required = {"identifiant"} if kind == "comptes" else {"titre", "description", "theme"}
        if not required.issubset(headers):
            raise ValidationError(
                "Colonnes manquantes : " + ", ".join(sorted(required - set(headers)))
            )
        result = []
        for n, row in enumerate(rows, 2):
            if n > MAX_ROWS + 1:
                raise ValidationError("Le fichier dépasse 100 lignes de données.")
            values = [str(x).strip() if x is not None else "" for x in row]
            if not any(values):
                continue
            if len(values) > len(headers) or any("\0" in v for v in values):
                raise ValidationError(f"Ligne {n} : colonnes ou caractères invalides.")
            result.append((n, dict(zip(headers, values, strict=False))))
        if not result:
            raise ValidationError("Aucune ligne à importer.")
        return result
    except ValidationError:
        raise
    except Exception as exc:
        # Workbook parsers may raise many format-specific exceptions on broken XML/ZIP.
        raise ValidationError(
            "Fichier illisible. Vérifiez le format et l’encodage UTF-8 du CSV."
        ) from exc
