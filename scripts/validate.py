#!/usr/bin/env python3
"""Check provenance, reference integrity, counts and full-text admission rules."""
import csv
from collections import Counter
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse, unquote

ROOT = Path(__file__).resolve().parents[1]


class ValidationError(Exception):
    """Raised when archive validation fails (never stripped by python -O)."""


def require(condition, message="Validation check failed"):
    if not condition:
        raise ValidationError(message)


def load(p):
    return json.loads((ROOT / p).read_text(encoding="utf-8"))


def main():
    # Check every JSON file, including evidence not reached by a specific rule.
    for path in (ROOT / 'data').rglob('*.json'):
        json.loads(path.read_text(encoding='utf-8'))
    from build_catalogue import build_outputs
    from catalogue_presentation import build_presentations
    for name, expected in build_outputs().items():
        path = ROOT / name
        require(path.is_file() and path.read_bytes() == expected, f'Stale generated file: {name}; run python scripts/build_catalogue.py')
    entries = load("data/discoveries/antiwarsongs.json")
    versions = load("data/versions.json")
    sources = load("data/sources.json")
    snapshot = load("data/discoveries/antiwarsongs.snapshot.json")
    stats = load("data/stats.json")
    ids = [r["id"] for r in entries]
    vids = [v["id"] for v in versions]
    require(len(ids) == len(set(ids)), "Duplicate discovery IDs")
    require(len(vids) == len(set(vids)), "Duplicate version IDs")
    require(len(entries) == snapshot["source_entries"] == stats["source_entries"], 'len(entries) == snapshot["source_entries"] == stats["source_entries"]')
    require(sum(r["lyric_blocks_at_source"] for r in entries) == snapshot["lyric_blocks"], 'sum(r["lyric_blocks_at_source"] for r in entries) == snapshot["lyric_blocks"]')
    require(sum(r["has_lyrics_at_source"] for r in entries) == snapshot["entries_with_lyrics"] == stats["entries_with_lyrics_at_source"], 'sum(r["has_lyrics_at_source"] for r in entries) == snapshot["entries_with_lyrics"] == stats["entries_with_lyrics_at_source"]')
    require(stats["supporting_entries"] + stats["entries_with_lyrics_at_source"] == len(entries), 'stats["supporting_entries"] + stats["entries_with_lyrics_at_source"] == len(entries)')
    require(stats["independent_version_total"] is None, "Do not publish unreviewed entries as independent versions")
    source_ids = {s["id"] for s in sources}
    require(len(source_ids) == len(sources), "Duplicate source IDs")
    for r in entries:
        require(r["source_id"] in source_ids, 'r["source_id"] in source_ids')
        require(urlparse(r["source_url"]).fragment == r["source_anchor"], 'urlparse(r["source_url"]).fragment == r["source_anchor"]')
        require(set(r["canonical_version_ids"]) <= set(vids), f"Dangling version reference: {r['id']}")
        require(r["has_lyrics_at_source"] == bool(r["lyric_blocks_at_source"]), 'r["has_lyrics_at_source"] == bool(r["lyric_blocks_at_source"])')
        require(r["heading_metadata_only"] and len(" ".join(r["heading_as_reported"])) <= 650, 'r["heading_metadata_only"] and len(" ".join(r["heading_as_reported"])) <= 650')
        require(r["local_lyrics_path"] is None, "Unreviewed AWS source texts must not masquerade as local full texts")
    book_entries = load("data/discoveries/song-yiwei-2022.json")
    book_snapshot = load("data/discoveries/song-yiwei-2022.snapshot.json")
    book_ids = [r["id"] for r in book_entries]
    require(len(book_ids) == len(set(book_ids)) == book_snapshot["source_entries"] == 44, 'len(book_ids) == len(set(book_ids)) == book_snapshot["source_entries"] == 44')
    require(not set(book_ids) & set(ids), "Discovery IDs collide across sources")
    require([r["book_entry"] for r in book_entries] == [f"1.{n}" for n in range(1, 34)] + [f"2.{n}" for n in range(1, 12)], '[r["book_entry"] for r in book_entries] == [f"1.{n}" for n in range(1, 34)] + [f"2.{n}" for n in range(1, 12)]')
    require(sum(r["section"] == 1 for r in book_entries) == book_snapshot["chinese_publication_entries"] == 33, 'sum(r["section"] == 1 for r in book_entries) == book_snapshot["chinese_publication_entries"] == 33')
    require(sum(r["section"] == 2 for r in book_entries) == book_snapshot["foreign_source_entries"] == 11, 'sum(r["section"] == 2 for r in book_entries) == book_snapshot["foreign_source_entries"] == 11')
    require(dict(Counter(r["language_code"] for r in book_entries if r["section"] == 2)) == book_snapshot["foreign_entries_by_language"], 'dict(Counter(r["language_code"] for r in book_entries if r["section"] == 2)) == book_snapshot["foreign_entries_by_language"]')
    require(book_snapshot["independent_version_total"] is None and book_snapshot["local_full_texts_added"] == 0, 'book_snapshot["independent_version_total"] is None and book_snapshot["local_full_texts_added"] == 0')
    require(not book_snapshot["source_pdf_distributed"], 'not book_snapshot["source_pdf_distributed"]')
    require(re.fullmatch(r"[0-9a-f]{64}", book_snapshot["source_pdf_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", book_snapshot["source_pdf_sha256"])')
    require(book_snapshot["source_pdf_pages"] == 397 and book_snapshot["source_pdf_bytes"] == 51752151, 'book_snapshot["source_pdf_pages"] == 397 and book_snapshot["source_pdf_bytes"] == 51752151')
    offset = book_snapshot["page_mapping"]["pdf_page_offset"]
    require(offset == 17, 'offset == 17')
    for pair in book_snapshot["page_mapping"]["visually_checked_pairs"]:
        require(pair["pdf_page"] == pair["book_page"] + offset, 'pair["pdf_page"] == pair["book_page"] + offset')
    reviewed = []
    for r in book_entries:
        require(r["source_id"] == book_snapshot["source_id"] and r["source_id"] in source_ids, 'r["source_id"] == book_snapshot["source_id"] and r["source_id"] in source_ids')
        require(r["pdf_page_start"] == r["book_page_start"] + offset, 'r["pdf_page_start"] == r["book_page_start"] + offset')
        require(1 <= r["pdf_page_start"] <= book_snapshot["source_pdf_pages"], '1 <= r["pdf_page_start"] <= book_snapshot["source_pdf_pages"]')
        require(r["review_status"] == "toc-reviewed", 'r["review_status"] == "toc-reviewed"')
        require(r["header_review_status"] in {"visually-reviewed", "pending"}, 'r["header_review_status"] in {"visually-reviewed", "pending"}')
        require(bool(r["reported_provenance"]) == (r["header_review_status"] == "visually-reviewed"), 'bool(r["reported_provenance"]) == (r["header_review_status"] == "visually-reviewed")')
        if r["header_review_status"] == "visually-reviewed":
            reviewed.append(r["book_entry"])
        for p in r["reported_provenance"]:
            require(p["citation"] and p["kind"].endswith("-reported"), 'p["citation"] and p["kind"].endswith("-reported")')
            require(p["evidence_book_page"] == r["book_page_start"], 'p["evidence_book_page"] == r["book_page_start"]')
            require(p["evidence_pdf_page"] == r["pdf_page_start"], 'p["evidence_pdf_page"] == r["pdf_page_start"]')
        require(set(r["related_version_ids"] + r["canonical_version_ids"]) <= set(vids), 'set(r["related_version_ids"] + r["canonical_version_ids"]) <= set(vids)')
        require(r["local_lyrics_path"] is None and r["rights_status"] == "unassessed", 'r["local_lyrics_path"] is None and r["rights_status"] == "unassessed"')
        require(r["facsimile_collation"] == "pending", 'r["facsimile_collation"] == "pending"')
    require(reviewed == book_snapshot["visually_reviewed_header_entries"], 'reviewed == book_snapshot["visually_reviewed_header_entries"]')
    for r in book_entries:
        verification = r.get("external_bibliographic_verification")
        if verification:
            require(urlparse(verification["url"]).scheme == "https", 'urlparse(verification["url"]).scheme == "https"')
            require(verification["scope"] and verification["reviewed_on"], 'verification["scope"] and verification["reviewed_on"]')
    from build_book_catalogue import render as render_book_catalogue
    require((ROOT / "catalogue/book-song-2022.md").read_text(encoding="utf-8") == render_book_catalogue(book_entries), "Stale book catalogue")
    allowed = {"public-domain-supported", "open-license-verified", "permission-verified"}
    listed_files = set()
    for v in versions:
        require(v["sources"] and all(urlparse(s["url"]).scheme in {"http","https"} for s in v["sources"]), 'v["sources"] and all(urlparse(s["url"]).scheme in {"http","https"} for s in v["sources"])')
        if v.get("digital_edition_source_id"):
            require(v["digital_edition_source_id"] in source_ids, 'v["digital_edition_source_id"] in source_ids')
        require(set(v.get("related_version_ids", [])) <= set(vids), 'set(v.get("related_version_ids", [])) <= set(vids)')
        require(len(v["stanza_mapping"]) == len(set(v["stanza_mapping"])), 'len(v["stanza_mapping"]) == len(set(v["stanza_mapping"]))')
        require(all(1 <= n <= 6 for n in v["stanza_mapping"]), 'all(1 <= n <= 6 for n in v["stanza_mapping"])')
        if estimate := v.get("source_publication_year_estimate"):
            require(v["source_publication_year"] is None, 'v["source_publication_year"] is None')
            require(isinstance(estimate["year"], int) and estimate["qualifier"] == "ca", 'isinstance(estimate["year"], int) and estimate["qualifier"] == "ca"')
            require(estimate["basis"] and urlparse(estimate["url"]).scheme == "https", 'estimate["basis"] and urlparse(estimate["url"]).scheme == "https"')
        for detail in v.get("stanza_mapping_details", []):
            require(1 <= detail["printed_stanza"] <= len(v["stanza_mapping"]), '1 <= detail["printed_stanza"] <= len(v["stanza_mapping"])')
            require(detail["predominant_french_stanza"] == v["stanza_mapping"][detail["printed_stanza"] - 1], 'detail["predominant_french_stanza"] == v["stanza_mapping"][detail["printed_stanza"] - 1]')
            require(detail["scope"] and detail["additional_french_stanzas"], 'detail["scope"] and detail["additional_french_stanzas"]')
            require(set(detail["additional_french_stanzas"]) <= set(range(1, 7)), 'set(detail["additional_french_stanzas"]) <= set(range(1, 7))')
        if not v["lyrics_path"]:
            continue
        require(v["rights"]["status"] in allowed and v["rights"]["evidence_urls"], 'v["rights"]["status"] in allowed and v["rights"]["evidence_urls"]')
        p = ROOT / v["lyrics_path"]
        require(p.is_file(), f"Missing text: {p}")
        body = p.read_text(encoding="utf-8")
        require(hashlib.sha256(body.encode()).hexdigest() == v["lyrics_sha256"], f"Text changed without updating record: {p}")
        require(len(body.split("```text\n",1)[1].split("```",1)[0].strip()) > 250, 'len(body.split("```text\\n",1)[1].split("```",1)[0].strip()) > 250')
        require("{{" not in body and "<script" not in body, '"{{" not in body and "<script" not in body')
        listed_files.add(p.resolve())
    require(listed_files == {p.resolve() for p in (ROOT / "lyrics").rglob("*.md")}, "Unregistered lyric text")
    require(len(listed_files) == stats["local_full_texts"], 'len(listed_files) == stats["local_full_texts"]')
    require(len(versions) == stats["curated_records"], 'len(versions) == stats["curated_records"]')
    with (ROOT / "catalogue/discoveries.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    require([r["id"] for r in rows] == ids, '[r["id"] for r in rows] == ids')
    viewer = (ROOT / "catalogue.html").read_text(encoding="utf-8")
    embedded = re.search(r'<script id="catalogue-data" type="application/json">(.*?)</script>', viewer, re.S)
    require(embedded, "Missing offline catalogue data")
    embedded_data = json.loads(embedded[1])
    require(embedded_data == {"entries": entries, "versions": versions, "stats": stats, "presentation": build_presentations(versions)}, "Stale offline catalogue")
    for p in (ROOT / "data/source-checks").glob("*.json"):
        check = json.loads(p.read_text(encoding="utf-8"))
        check_ids = set(check["version_ids"])
        require(len(check_ids) == len(check["version_ids"]) and check_ids <= set(vids), 'len(check_ids) == len(check["version_ids"]) and check_ids <= set(vids)')
        require((ROOT / check["report_path"]).is_file(), '(ROOT / check["report_path"]).is_file()')
        admitted_ids = {v["id"] for v in versions if v["id"] in check_ids and v["lyrics_path"]}
        require(admitted_ids == set(check["full_text_version_ids"]), 'admitted_ids == set(check["full_text_version_ids"])')
        snapshot_urls = set()
        for page_snapshot in check["snapshots"]:
            require(urlparse(page_snapshot["url"]).scheme == "https" and page_snapshot["url"] not in snapshot_urls, 'urlparse(page_snapshot["url"]).scheme == "https" and page_snapshot["url"] not in snapshot_urls')
            snapshot_urls.add(page_snapshot["url"])
            require(page_snapshot["snapshot_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", page_snapshot["snapshot_sha256"]), 'page_snapshot["snapshot_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", page_snapshot["snapshot_sha256"])')
            require(not page_snapshot["snapshot_distributed"] and page_snapshot["encoding"], 'not page_snapshot["snapshot_distributed"] and page_snapshot["encoding"]')
        for part in check["serial_parts"]:
            require(part["version_id"] in check_ids and part["url"] in snapshot_urls, 'part["version_id"] in check_ids and part["url"] in snapshot_urls')
            require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", part["publication_date_as_reported"]), 're.fullmatch(r"\\d{4}-\\d{2}-\\d{2}", part["publication_date_as_reported"])')
            require(part["stanza_numbers_in_web"] and set(part["stanza_numbers_in_web"]) <= set(range(1, 7)), 'part["stanza_numbers_in_web"] and set(part["stanza_numbers_in_web"]) <= set(range(1, 7))')
        for conflict in check["date_conflicts"]:
            require(conflict["version_id"] in check_ids and conflict["status"], 'conflict["version_id"] in check_ids and conflict["status"]')
            require(len({claim["date"] for claim in conflict["claims"]}) >= 2, 'len({claim["date"] for claim in conflict["claims"]}) >= 2')
            require(all(claim.get("url") or claim.get("source_id") in source_ids for claim in conflict["claims"]), 'all(claim.get("url") or claim.get("source_id") in source_ids for claim in conflict["claims"])')
        for version_id in check_ids:
            v = next(v for v in versions if v["id"] == version_id)
            require(v["review"]["source_check_record"] == str(p.relative_to(ROOT)), 'v["review"]["source_check_record"] == str(p.relative_to(ROOT))')
            require(v["review"]["source_check_report"] == check["report_path"], 'v["review"]["source_check_report"] == check["report_path"]')
            if check["facsimiles_obtained"] == 0:
                require(v["review"]["facsimile_collation"] == "pending", 'v["review"]["facsimile_collation"] == "pending"')
        if "pdf_evidence" in check:
            pdfs = check["pdf_evidence"]
            require(sum(pdf["counts_as_facsimile"] for pdf in pdfs) == check["facsimiles_obtained"], 'sum(pdf["counts_as_facsimile"] for pdf in pdfs) == check["facsimiles_obtained"]')
            for pdf in pdfs:
                require(pdf["source_id"] in source_ids and pdf["url"] in snapshot_urls, 'pdf["source_id"] in source_ids and pdf["url"] in snapshot_urls')
                require(pdf["pdf_bytes"] > 0 and pdf["pdf_pages"] > 0 and not pdf["pdf_distributed"], 'pdf["pdf_bytes"] > 0 and pdf["pdf_pages"] > 0 and not pdf["pdf_distributed"]')
                require(re.fullmatch(r"[0-9a-f]{64}", pdf["pdf_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", pdf["pdf_sha256"])')
                require(re.fullmatch(r"[0-9a-f]{40}", pdf["pdf_sha1"]), 're.fullmatch(r"[0-9a-f]{40}", pdf["pdf_sha1"])')
                evidence = next(s for s in check["snapshots"] if s["url"] == pdf["url"])
                require(evidence["snapshot_bytes"] == pdf["pdf_bytes"], 'evidence["snapshot_bytes"] == pdf["pdf_bytes"]')
                require(evidence["snapshot_sha256"] == pdf["pdf_sha256"], 'evidence["snapshot_sha256"] == pdf["pdf_sha256"]')
                require(pdf["publication_locator"] and pdf["review_scope"], 'pdf["publication_locator"] and pdf["review_scope"]')
                reviewed_pages = pdf["visually_reviewed_pdf_pages"]
                require(all(1 <= page <= pdf["pdf_pages"] for page in reviewed_pages), 'all(1 <= page <= pdf["pdf_pages"] for page in reviewed_pages)')
                require(all(pair["pdf_page"] in reviewed_pages for pair in pdf["page_mapping"]), 'all(pair["pdf_page"] in reviewed_pages for pair in pdf["page_mapping"])')
                require(len(pdf["stanza_mapping_verified"]) == len(set(pdf["stanza_mapping_verified"])), 'len(pdf["stanza_mapping_verified"]) == len(set(pdf["stanza_mapping_verified"]))')
                require(set(pdf["stanza_mapping_verified"]) <= set(range(1, 7)), 'set(pdf["stanza_mapping_verified"]) <= set(range(1, 7))')
            for reading in check.get("unresolved_readings", []):
                v = next(v for v in versions if v["id"] == reading["version_id"])
                require(v["id"] in check_ids and reading["id"] in v["review"]["unresolved_reading_ids"], 'v["id"] in check_ids and reading["id"] in v["review"]["unresolved_reading_ids"]')
                require(v["review"]["facsimile_collation"] == "reviewed-with-unresolved-readings", 'v["review"]["facsimile_collation"] == "reviewed-with-unresolved-readings"')
                require(reading["marker"] in (ROOT / v["lyrics_path"]).read_text(encoding="utf-8"), 'reading["marker"] in (ROOT / v["lyrics_path"]).read_text(encoding="utf-8")')
                require(reading["candidates"] and reading["status"] == "pending-review", 'reading["candidates"] and reading["status"] == "pending-review"')
                require(any(pair["pdf_page"] == reading["pdf_page"] and pair["printed_page"] == reading["printed_page"]
                           for pdf in pdfs for pair in pdf["page_mapping"]), 'any(pair["pdf_page"] == reading["pdf_page"] and pair["printed_page"] == reading["printed_page"]\n                           for pdf in pdfs for pair in pdf["page_mapping"])')
        for reading in check.get("resolved_readings", []):
            v = next(v for v in versions if v["id"] == reading["version_id"])
            require(v["id"] in check_ids, 'v["id"] in check_ids')
            require(reading["status"] == "resolved-human-reviewed", 'reading["status"] == "resolved-human-reviewed"')
            require(reading["resolved_on"] and reading["resolution_basis"], 'reading["resolved_on"] and reading["resolution_basis"]')
            require(reading["id"] in v["review"]["resolved_reading_ids"], 'reading["id"] in v["review"]["resolved_reading_ids"]')
            require(reading["id"] not in v["review"]["unresolved_reading_ids"], 'reading["id"] not in v["review"]["unresolved_reading_ids"]')
            body = (ROOT / v["lyrics_path"]).read_text(encoding="utf-8")
            lyrics = body.split("```text\n", 1)[1].split("```", 1)[0]
            require(reading["marker"] not in lyrics, 'reading["marker"] not in lyrics')
            require(reading["resolved_line"] in lyrics.splitlines(), 'reading["resolved_line"] in lyrics.splitlines()')
        if "image_evidence" in check:
            images = check["image_evidence"]
            require(len({im["url"] for im in images}) == len(images), 'len({im["url"] for im in images}) == len(images)')
            for im in images:
                require(urlparse(im["url"]).scheme == "https", 'urlparse(im["url"]).scheme == "https"')
                require(im["snapshot_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", im["snapshot_sha256"]), 'im["snapshot_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", im["snapshot_sha256"])')
                require(im["width"] > 0 and im["height"] > 0 and not im["snapshot_distributed"], 'im["width"] > 0 and im["height"] > 0 and not im["snapshot_distributed"]')
                require(im["visually_reviewed_on"] and im["review_scope"] and im["classification"], 'im["visually_reviewed_on"] and im["review_scope"] and im["classification"]')
                if im["counts_as_facsimile"]:
                    require(im["classification"] in {"original-publication-crop", "original-publication-page"}, 'im["classification"] in {"original-publication-crop", "original-publication-page"}')
                    require(im["publication_locator_as_reported"], 'im["publication_locator_as_reported"]')
            require(sum(im["counts_as_facsimile"] for im in images) == check["facsimiles_obtained"], 'sum(im["counts_as_facsimile"] for im in images) == check["facsimiles_obtained"]')
        for issue in check.get("issues", []):
            require(issue["manifest_url"] in snapshot_urls and issue["oai_url"] in snapshot_urls, 'issue["manifest_url"] in snapshot_urls and issue["oai_url"] in snapshot_urls')
            pages = [im for im in check["image_evidence"] if im.get("issue_number") == issue["issue_number"]]
            require(len(pages) == issue["downloaded_full_pages"] == issue["manifest_canvas_count"], 'len(pages) == issue["downloaded_full_pages"] == issue["manifest_canvas_count"]')
            require(sorted(im["printed_page"] for im in pages) == list(range(1, issue["manifest_canvas_count"] + 1)), 'sorted(im["printed_page"] for im in pages) == list(range(1, issue["manifest_canvas_count"] + 1))')
            require(all(im["classification"] == "original-publication-page" and im["masthead_date_verified"] == issue["publication_date_verified"] for im in pages), 'all(im["classification"] == "original-publication-page" and im["masthead_date_verified"] == issue["publication_date_verified"] for im in pages)')
        for part in check.get("publication_parts", []):
            require(part["version_id"] in check_ids, 'part["version_id"] in check_ids')
            require(set(part["stanza_numbers_in_original"]) <= set(range(1, 7)), 'set(part["stanza_numbers_in_original"]) <= set(range(1, 7))')
            require(any(im["issue_number"] == part["issue_number"] and im["printed_page"] == part["printed_page"] for im in check["image_evidence"]), 'any(im["issue_number"] == part["issue_number"] and im["printed_page"] == part["printed_page"] for im in check["image_evidence"])')
        for difference in check.get("preliminary_differences", []):
            require(difference["facsimile"] and difference["web"] and difference["locator"], 'difference["facsimile"] and difference["web"] and difference["locator"]')
        if "masthead_facsimile_evidence" in check:
            lyric_page = check["local_facsimile_evidence"]
            masthead = check["masthead_facsimile_evidence"]
            for evidence in (lyric_page, masthead):
                require(evidence["source_id"] in source_ids, 'evidence["source_id"] in source_ids')
                require(evidence["classification"] == "original-newspaper-page-facsimile", 'evidence["classification"] == "original-newspaper-page-facsimile"')
                require(evidence["pdf_pages"] == 1 and evidence["pdf_bytes"] > 0, 'evidence["pdf_pages"] == 1 and evidence["pdf_bytes"] > 0')
                require(re.fullmatch(r"[0-9a-f]{64}", evidence["pdf_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", evidence["pdf_sha256"])')
                require(re.fullmatch(r"[0-9a-f]{40}", evidence["pdf_sha1"]), 're.fullmatch(r"[0-9a-f]{40}", evidence["pdf_sha1"])')
                require(not evidence["pdf_distributed"] and evidence["masthead_date_verified"], 'not evidence["pdf_distributed"] and evidence["masthead_date_verified"]')
                raster = evidence["embedded_raster"]
                require(raster["width"] > 0 and raster["height"] > 0 and raster["bytes"] > 0, 'raster["width"] > 0 and raster["height"] > 0 and raster["bytes"] > 0')
                require(re.fullmatch(r"[0-9a-f]{64}", raster["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", raster["sha256"])')
                require(not raster["image_distributed"], 'not raster["image_distributed"]')
            link = check["same_issue_linkage"]
            require(link["printed_pages"] == [masthead["printed_page"], lyric_page["printed_page"]], 'link["printed_pages"] == [masthead["printed_page"], lyric_page["printed_page"]]')
            require(link["page1_boundary_reading"] and link["page2_boundary_reading"] and link["boundary_locator"], 'link["page1_boundary_reading"] and link["page2_boundary_reading"] and link["boundary_locator"]')
            require(masthead["printed_date_reading"] and masthead["publication_date"] == check["date_conflicts"][0]["adopted_date"], 'masthead["printed_date_reading"] and masthead["publication_date"] == check["date_conflicts"][0]["adopted_date"]')
            require(check["facsimiles_obtained"] == 2 and masthead["pdf_sha256"] != lyric_page["pdf_sha256"], 'check["facsimiles_obtained"] == 2 and masthead["pdf_sha256"] != lyric_page["pdf_sha256"]')
        if "stanza_mapping_verified" in check:
            require(len(check["version_ids"]) == 1, 'len(check["version_ids"]) == 1')
            v = next(v for v in versions if v["id"] == check["version_ids"][0])
            require(v["stanza_mapping"] == check["stanza_mapping_verified"], 'v["stanza_mapping"] == check["stanza_mapping_verified"]')
        digital = check.get("digital_edition_evidence")
        if digital:
            require(digital["source_id"] in source_ids, 'digital["source_id"] in source_ids')
            require(digital["classification"] == "mixed-digital-text-and-raster-newspaper-edition", 'digital["classification"] == "mixed-digital-text-and-raster-newspaper-edition"')
            require(digital["pdf_bytes"] > 0 and digital["pdf_pages"] > 0, 'digital["pdf_bytes"] > 0 and digital["pdf_pages"] > 0')
            require(re.fullmatch(r"[0-9a-f]{64}", digital["pdf_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", digital["pdf_sha256"])')
            require(re.fullmatch(r"[0-9a-f]{40}", digital["pdf_sha1"]), 're.fullmatch(r"[0-9a-f]{40}", digital["pdf_sha1"])')
            require(1 <= digital["pdf_page"] <= digital["pdf_pages"], '1 <= digital["pdf_page"] <= digital["pdf_pages"]')
            require(digital["pdf_page"] in digital["visually_reviewed_pdf_pages"], 'digital["pdf_page"] in digital["visually_reviewed_pdf_pages"]')
            require(all(1 <= page <= digital["pdf_pages"] for page in digital["visually_reviewed_pdf_pages"]), 'all(1 <= page <= digital["pdf_pages"] for page in digital["visually_reviewed_pdf_pages"])')
            require(digital["publication_citation"] and digital["review_scope"], 'digital["publication_citation"] and digital["review_scope"]')
            require(not digital["pdf_distributed"] and digital["metadata_is_not_original_publication_evidence"], 'not digital["pdf_distributed"] and digital["metadata_is_not_original_publication_evidence"]')
            if digital["public_download_url"]:
                require(urlparse(digital["public_download_url"]).scheme == "https", 'urlparse(digital["public_download_url"]).scheme == "https"')
            else:
                require(digital["download_provenance_status"] == "not-established", 'digital["download_provenance_status"] == "not-established"')
            raster = digital["embedded_score_raster"]
            require(raster["classification"] == "score-raster-embedded-in-digital-edition", 'raster["classification"] == "score-raster-embedded-in-digital-edition"')
            require(raster["bytes"] > 0 and raster["width"] > 0 and raster["height"] > 0, 'raster["bytes"] > 0 and raster["width"] > 0 and raster["height"] > 0')
            require(re.fullmatch(r"[0-9a-f]{64}", raster["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", raster["sha256"])')
            require(re.fullmatch(r"[0-9a-f]{40}", raster["sha1"]), 're.fullmatch(r"[0-9a-f]{40}", raster["sha1"])')
            require(not raster["image_distributed"] and raster["display_transform"], 'not raster["image_distributed"] and raster["display_transform"]')
            require(all(next(v for v in versions if v["id"] == vid)["digital_edition_source_id"] == digital["source_id"] for vid in check_ids), 'all(next(v for v in versions if v["id"] == vid)["digital_edition_source_id"] == digital["source_id"] for vid in check_ids)')
    for p in (ROOT / "data/collations").glob("*.json"):
        collation = json.loads(p.read_text(encoding="utf-8"))
        require(set(collation["version_ids"]) <= set(vids), 'set(collation["version_ids"]) <= set(vids)')
        require((ROOT / collation["report_path"]).is_file(), '(ROOT / collation["report_path"]).is_file()')
        facsimile = collation["facsimile"]
        require(re.fullmatch(r"[0-9a-f]{64}", facsimile["pdf_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", facsimile["pdf_sha256"])')
        require(re.fullmatch(r"[0-9a-f]{40}", facsimile["pdf_sha1"]), 're.fullmatch(r"[0-9a-f]{40}", facsimile["pdf_sha1"])')
        require(facsimile["pdf_bytes"] > 0 and not facsimile["scan_distributed"], 'facsimile["pdf_bytes"] > 0 and not facsimile["scan_distributed"]')
        require(all(urlparse(facsimile[k]).scheme == "https" for k in ["file_page_url", "index_url", "download_url"]), 'all(urlparse(facsimile[k]).scheme == "https" for k in ["file_page_url", "index_url", "download_url"])')
        pairs = collation["page_mapping"]["visually_checked_pairs"]
        printed_pages = {pair["printed_page"] for pair in pairs}
        require(len(printed_pages) == len(pairs), 'len(printed_pages) == len(pairs)')
        require(all(1 <= pair["pdf_page"] <= facsimile["pdf_pages"] for pair in pairs), 'all(1 <= pair["pdf_page"] <= facsimile["pdf_pages"] for pair in pairs)')
        if collation.get("record_kind") == "edition-facsimile-vs-web":
            require(collation["edition_differences"] and collation["comparison_limit"], 'collation["edition_differences"] and collation["comparison_limit"]')
            for difference in collation["edition_differences"]:
                require(difference["printed_page"] in printed_pages, 'difference["printed_page"] in printed_pages')
                require(difference["facsimile"] and difference["web"], 'difference["facsimile"] and difference["web"]')
                require({difference["facsimile_version_id"], difference["web_version_id"]} <= set(collation["version_ids"]), '{difference["facsimile_version_id"], difference["web_version_id"]} <= set(collation["version_ids"])')
            for reading in collation["unresolved_readings"]:
                require(reading["printed_page"] in printed_pages, 'reading["printed_page"] in printed_pages')
                require(reading["version_id"] in collation["version_ids"], 'reading["version_id"] in collation["version_ids"]')
                require(reading["status"] == "pending-human-review" and reading["candidates"], 'reading["status"] == "pending-human-review" and reading["candidates"]')
                v = next(v for v in versions if v["id"] == reading["version_id"])
                require(reading["id"] in v["review"]["unresolved_reading_ids"], 'reading["id"] in v["review"]["unresolved_reading_ids"]')
                require(v["review"]["facsimile_collation"] == "reviewed-with-unresolved-readings", 'v["review"]["facsimile_collation"] == "reviewed-with-unresolved-readings"')
                require(reading["marker"] in (ROOT / v["lyrics_path"]).read_text(encoding="utf-8"), 'reading["marker"] in (ROOT / v["lyrics_path"]).read_text(encoding="utf-8")')
                crop = ROOT / reading["detail_crop_path"]
                require(crop.is_file() and hashlib.sha256(crop.read_bytes()).hexdigest() == reading["detail_crop_sha256"], 'crop.is_file() and hashlib.sha256(crop.read_bytes()).hexdigest() == reading["detail_crop_sha256"]')
            for reading in collation.get("resolved_readings", []):
                require(reading["printed_page"] in printed_pages, 'reading["printed_page"] in printed_pages')
                require(reading["version_id"] in collation["version_ids"], 'reading["version_id"] in collation["version_ids"]')
                require(reading["status"] == "resolved-human-reviewed", 'reading["status"] == "resolved-human-reviewed"')
                require(reading["resolved_on"] and reading["resolution_basis"], 'reading["resolved_on"] and reading["resolution_basis"]')
                v = next(v for v in versions if v["id"] == reading["version_id"])
                require(reading["id"] in v["review"]["resolved_reading_ids"], 'reading["id"] in v["review"]["resolved_reading_ids"]')
                require(reading["id"] not in v["review"]["unresolved_reading_ids"], 'reading["id"] not in v["review"]["unresolved_reading_ids"]')
                body = (ROOT / v["lyrics_path"]).read_text(encoding="utf-8")
                lyrics = body.split("```text\n", 1)[1].split("```", 1)[0]
                require(reading["marker"] not in lyrics, 'reading["marker"] not in lyrics')
                require(reading["resolved_line"] in lyrics.splitlines(), 'reading["resolved_line"] in lyrics.splitlines()')
                crop = ROOT / reading["detail_crop_path"]
                require(crop.is_file() and hashlib.sha256(crop.read_bytes()).hexdigest() == reading["detail_crop_sha256"], 'crop.is_file() and hashlib.sha256(crop.read_bytes()).hexdigest() == reading["detail_crop_sha256"]')
        else:
            for difference in collation["wording_differences"]:
                require(difference["preface"] and difference["score"], 'difference["preface"] and difference["score"]')
                require(difference["preface_printed_page"] in printed_pages, 'difference["preface_printed_page"] in printed_pages')
                require(difference["score_printed_page"] in printed_pages, 'difference["score_printed_page"] in printed_pages')
            for difference in collation["web_transcription_differences"]:
                require(difference["printed_page"] in printed_pages, 'difference["printed_page"] in printed_pages')
        for version_id in collation["version_ids"]:
            v = next(v for v in versions if v["id"] == version_id)
            require(v["review"]["collation_record"] == str(p.relative_to(ROOT)), 'v["review"]["collation_record"] == str(p.relative_to(ROOT))')
            require(v["review"]["collation_report"] == collation["report_path"], 'v["review"]["collation_report"] == collation["report_path"]')
            require(v["review"]["scope"], 'v["review"]["scope"]')
    # Score editions and partial publication claims are separate from lyric counts.
    score_ids = set()
    for p in (ROOT / "data/score-editions").glob("*.json"):
        score = json.loads(p.read_text(encoding="utf-8"))
        require(score["id"] == p.stem and score["id"] not in score_ids, 'score["id"] == p.stem and score["id"] not in score_ids')
        score_ids.add(score["id"])
        require(score["kind"] == "printed-score-edition" and score["source_id"] in source_ids, 'score["kind"] == "printed-score-edition" and score["source_id"] in source_ids')
        require((ROOT / score["review"]["report_path"]).is_file(), '(ROOT / score["review"]["report_path"]).is_file()')
        require(set(score["related_lyric_version_ids"]) <= set(vids), 'set(score["related_lyric_version_ids"]) <= set(vids)')
        require(score["publication_year_basis"] and score["shelfmark"], 'score["publication_year_basis"] and score["shelfmark"]')
        require(not score["counts_as_new_lyric_identity"] and not score["counts_as_new_lyric_full_text"], 'not score["counts_as_new_lyric_identity"] and not score["counts_as_new_lyric_full_text"]')
        images = score["images"]
        require(len(images) == score["downloaded_view_count"] == score["manifest_view_count"], 'len(images) == score["downloaded_view_count"] == score["manifest_view_count"]')
        require([im["view"] for im in images] == list(range(1, len(images) + 1)), '[im["view"] for im in images] == list(range(1, len(images) + 1))')
        require(score["visually_reviewed_views"] == [im["view"] for im in images], 'score["visually_reviewed_views"] == [im["view"] for im in images]')
        require(sum(im["contains_independent_printed_content"] for im in images) == score["catalogued_printed_pages"], 'sum(im["contains_independent_printed_content"] for im in images) == score["catalogued_printed_pages"]')
        require(len({im["url"] for im in images}) == len(images), 'len({im["url"] for im in images}) == len(images)')
        for evidence in images + score["metadata_snapshots"]:
            require(urlparse(evidence["url"]).scheme == "https", 'urlparse(evidence["url"]).scheme == "https"')
            require(evidence["snapshot_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"]), 'evidence["snapshot_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"])')
            require(not evidence["snapshot_distributed_in_repository"], 'not evidence["snapshot_distributed_in_repository"]')
        for im in images:
            require(im["width"] > 0 and im["height"] > 0 and im["role"] and im["visually_reviewed_on"], 'im["width"] > 0 and im["height"] > 0 and im["role"] and im["visually_reviewed_on"]')
        require(len(score["stanza_mapping"]) == len(set(score["stanza_mapping"])), 'len(score["stanza_mapping"]) == len(set(score["stanza_mapping"]))')
        require(set(score["stanza_mapping"]) <= set(range(1, 7)), 'set(score["stanza_mapping"]) <= set(range(1, 7))')
    for p in (ROOT / "data/publication-checks").glob("*.json"):
        claim = json.loads(p.read_text(encoding="utf-8"))
        require(claim["id"] == p.stem and claim["kind"] == "publication-claim-check", 'claim["id"] == p.stem and claim["kind"] == "publication-claim-check"')
        require(claim["source_id"] in source_ids and (ROOT / claim["report_path"]).is_file(), 'claim["source_id"] in source_ids and (ROOT / claim["report_path"]).is_file()')
        require(not claim["counts_as_new_lyric_identity"] and not claim["counts_as_new_lyric_full_text"], 'not claim["counts_as_new_lyric_identity"] and not claim["counts_as_new_lyric_full_text"]')
        pdf = claim["pdf_evidence"]
        require(pdf.get("source_id", claim["source_id"]) in source_ids, 'pdf.get("source_id", claim["source_id"]) in source_ids')
        require(pdf["bytes"] > 0 and pdf["pages"] > 0 and not pdf["pdf_distributed_in_repository"], 'pdf["bytes"] > 0 and pdf["pages"] > 0 and not pdf["pdf_distributed_in_repository"]')
        require(re.fullmatch(r"[0-9a-f]{64}", pdf["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", pdf["sha256"])')
        require(re.fullmatch(r"[0-9a-f]{40}", pdf["sha1"]), 're.fullmatch(r"[0-9a-f]{40}", pdf["sha1"])')
        require(pdf["classification"] and pdf["excerpt_scope"] and pdf["attribution_basis"], 'pdf["classification"] and pdf["excerpt_scope"] and pdf["attribution_basis"]')
        require(all(1 <= page <= pdf["pages"] for page in pdf["visually_reviewed_pdf_pages"]), 'all(1 <= page <= pdf["pages"] for page in pdf["visually_reviewed_pdf_pages"])')
        require(pdf["printed_target_page"] in pdf["visually_reviewed_pdf_pages"], 'pdf["printed_target_page"] in pdf["visually_reviewed_pdf_pages"]')
        if not claim["original_newspaper_facsimile_obtained"]:
            require(claim["claim_under_review"]["status"] == "not-verified-against-original-newspaper", 'claim["claim_under_review"]["status"] == "not-verified-against-original-newspaper"')
            require(claim["open_questions"], 'claim["open_questions"]')
        else:
            original = claim["original_pdf_evidence"]
            require(original["source_id"] == claim["source_id"] and original["source_id"] in source_ids, 'original["source_id"] == claim["source_id"] and original["source_id"] in source_ids')
            require(original["classification"] == "original-newspaper-facsimile", 'original["classification"] == "original-newspaper-facsimile"')
            require(original["bytes"] > 0 and original["pages"] > 0, 'original["bytes"] > 0 and original["pages"] > 0')
            require(not original["pdf_distributed_in_repository"], 'not original["pdf_distributed_in_repository"]')
            require(re.fullmatch(r"[0-9a-f]{64}", original["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", original["sha256"])')
            require(re.fullmatch(r"[0-9a-f]{40}", original["sha1"]), 're.fullmatch(r"[0-9a-f]{40}", original["sha1"])')
            grouped_pages = [page for group in original["issue_groups"] for page in group["pdf_pages"]]
            require(sorted(grouped_pages) == list(range(1, original["pages"] + 1)), 'sorted(grouped_pages) == list(range(1, original["pages"] + 1))')
            require(all(1 <= page <= original["pages"] for page in original["visually_reviewed_pdf_pages"]), 'all(1 <= page <= original["pages"] for page in original["visually_reviewed_pdf_pages"])')
            target_group = next(group for group in original["issue_groups"]
                                if group["catalogued_issue_number"] == original["masthead_issue_number"])
            require(original["masthead_pdf_page"] in target_group["pdf_pages"], 'original["masthead_pdf_page"] in target_group["pdf_pages"]')
            require(original["target_pdf_page"] in target_group["pdf_pages"], 'original["target_pdf_page"] in target_group["pdf_pages"]')
            require(target_group["pdf_pages"][original["target_first_issue_leaf"] - 1] == original["target_pdf_page"], 'target_group["pdf_pages"][original["target_first_issue_leaf"] - 1] == original["target_pdf_page"]')
            require(original["target_pdf_page"] in original["visually_reviewed_pdf_pages"], 'original["target_pdf_page"] in original["visually_reviewed_pdf_pages"]')
            require(original["review_scope"] and original["attribution_basis"] and original["excerpt_scope"], 'original["review_scope"] and original["attribution_basis"] and original["excerpt_scope"]')
            require([im["pdf_page"] for im in original["embedded_images"]] == list(range(1, original["pages"] + 1)), '[im["pdf_page"] for im in original["embedded_images"]] == list(range(1, original["pages"] + 1))')
            for im in original["embedded_images"]:
                require(im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0, 'im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0')
                require(re.fullmatch(r"[0-9a-f]{64}", im["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", im["sha256"])')
                require(not im["image_distributed_in_repository"] and im["extraction_basis"], 'not im["image_distributed_in_repository"] and im["extraction_basis"]')
            for evidence in original["metadata_snapshots"]:
                require(urlparse(evidence["url"]).scheme == "https", 'urlparse(evidence["url"]).scheme == "https"')
                require(evidence["snapshot_bytes"] > 0, 'evidence["snapshot_bytes"] > 0')
                require(re.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"])')
                require(not evidence["snapshot_distributed_in_repository"], 'not evidence["snapshot_distributed_in_repository"]')
            if claim["claim_under_review"]["status"] == "not-supported-by-inspected-original-article":
                require(original["main_stanzas_verified"] == [], 'original["main_stanzas_verified"] == []')
                require(original["french_refrain_reading"] and claim["open_questions"], 'original["french_refrain_reading"] and claim["open_questions"]')
            for evidence in claim.get("claim_history_evidence", []):
                require(evidence["source_id"] in source_ids and evidence["observation"], 'evidence["source_id"] in source_ids and evidence["observation"]')
                if "pages" in evidence:
                    require(all(1 <= page <= evidence["pages"] for page in evidence["visually_reviewed_pdf_pages"]), 'all(1 <= page <= evidence["pages"] for page in evidence["visually_reviewed_pdf_pages"])')
                    require(set(evidence["target_pdf_pages"]) <= set(evidence["visually_reviewed_pdf_pages"]), 'set(evidence["target_pdf_pages"]) <= set(evidence["visually_reviewed_pdf_pages"])')
                    require(len(evidence["target_pdf_pages"]) == len(evidence["target_printed_pages"]), 'len(evidence["target_pdf_pages"]) == len(evidence["target_printed_pages"])')
                    require(evidence["bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", evidence["sha256"]), 'evidence["bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", evidence["sha256"])')
                    require(not evidence["pdf_distributed_in_repository"], 'not evidence["pdf_distributed_in_repository"]')
                if evidence.get("web_transcription_only"):
                    require(not evidence["original_page_obtained"] and evidence["scope"], 'not evidence["original_page_obtained"] and evidence["scope"]')
                digital = evidence.get("digital_edition_evidence")
                if digital:
                    require(digital["source_id"] in source_ids, 'digital["source_id"] in source_ids')
                    require(digital["bytes"] > 0 and digital["pages"] > 0, 'digital["bytes"] > 0 and digital["pages"] > 0')
                    require(re.fullmatch(r"[0-9a-f]{64}", digital["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", digital["sha256"])')
                    require(re.fullmatch(r"[0-9a-f]{40}", digital["sha1"]), 're.fullmatch(r"[0-9a-f]{40}", digital["sha1"])')
                    require(digital["classification"] == "mixed-digital-text-and-raster-newspaper-edition", 'digital["classification"] == "mixed-digital-text-and-raster-newspaper-edition"')
                    require(not digital["pdf_distributed_in_repository"], 'not digital["pdf_distributed_in_repository"]')
                    require(not digital["original_printed_glyphs_verified"], 'not digital["original_printed_glyphs_verified"]')
                    require(not digital["unretypeset_original_page_obtained"], 'not digital["unretypeset_original_page_obtained"]')
                    require(all(1 <= page <= digital["pages"] for page in digital["visually_reviewed_pdf_pages"]), 'all(1 <= page <= digital["pages"] for page in digital["visually_reviewed_pdf_pages"])')
                    require({digital["target_pdf_page"], digital["masthead_pdf_page"]} <= set(digital["visually_reviewed_pdf_pages"]), '{digital["target_pdf_page"], digital["masthead_pdf_page"]} <= set(digital["visually_reviewed_pdf_pages"])')
                    require(digital["printed_page_in_digital_page"] > 0, 'digital["printed_page_in_digital_page"] > 0')
                    require(digital["review_scope"] and digital["reading_basis"] and digital["claim_sentence_reading"], 'digital["review_scope"] and digital["reading_basis"] and digital["claim_sentence_reading"]')
                    if digital["text_extraction_status"] == "unreliable-font-encoding":
                        require(any(not font["has_ToUnicode"] for font in digital["page5_fonts"]), 'any(not font["has_ToUnicode"] for font in digital["page5_fonts"])')
                    for im in digital["page5_image_objects"]:
                        require(im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0, 'im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0')
                        require(re.fullmatch(r"[0-9a-f]{64}", im["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", im["sha256"])')
                    history = digital.get("reading_review_history", [])
                    if history:
                        adopted = [h for h in history if h["status"] == "adopted"]
                        require(len(adopted) == 1, 'len(adopted) == 1')
                        require(adopted[0]["reading_fragment"] in digital["claim_sentence_reading"], 'adopted[0]["reading_fragment"] in digital["claim_sentence_reading"]')
                        require(all(h["status"] in {"adopted", "superseded"} and h["reviewed_on"] for h in history), 'all(h["status"] in {"adopted", "superseded"} and h["reviewed_on"] for h in history)')
            for check in claim.get("related_text_checks", []):
                require(check["source_id"] in source_ids and (ROOT / check["report_path"]).is_file(), 'check["source_id"] in source_ids and (ROOT / check["report_path"]).is_file()')
                require(check["review_scope"] and check["observation"], 'check["review_scope"] and check["observation"]')
                require(isinstance(check["three_stanza_selection_statement_found"], bool), 'isinstance(check["three_stanza_selection_statement_found"], bool)')
                require(isinstance(check["direct_personal_selection_evidence_found"], bool), 'isinstance(check["direct_personal_selection_evidence_found"], bool)')
                snapshots = check.get("snapshots", []) + check.get("metadata_snapshots", [])
                for evidence in snapshots:
                    require(urlparse(evidence["url"]).scheme == "https" and evidence["snapshot_bytes"] > 0, 'urlparse(evidence["url"]).scheme == "https" and evidence["snapshot_bytes"] > 0')
                    require(re.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"])')
                    require(not evidence["snapshot_distributed_in_repository"], 'not evidence["snapshot_distributed_in_repository"]')
                if check["classification"] == "original-journal-page-images":
                    images = check["images"]
                    ids = [im["archive_item_id"] for im in images]
                    require(len(ids) == len(set(ids)) == check["downloaded_image_count"], 'len(ids) == len(set(ids)) == check["downloaded_image_count"]')
                    require(set(check["article_image_item_ids"]) <= set(ids), 'set(check["article_image_item_ids"]) <= set(ids)')
                    article_images = [im for im in images if im["archive_item_id"] in check["article_image_item_ids"]]
                    require(check["article_printed_pages"] == [im["printed_page"] for im in article_images if im["printed_page"] is not None], 'check["article_printed_pages"] == [im["printed_page"] for im in article_images if im["printed_page"] is not None]')
                    for im in images:
                        require(urlparse(im["url"]).scheme == "https", 'urlparse(im["url"]).scheme == "https"')
                        require(im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0, 'im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0')
                        require(re.fullmatch(r"[0-9a-f]{64}", im["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", im["sha256"])')
                        require(im["printed_page"] is None or im["printed_page"] > 0, 'im["printed_page"] is None or im["printed_page"] > 0')
                        require(im["role"] and im["page_number_basis"] and im["visually_reviewed_on"], 'im["role"] and im["page_number_basis"] and im["visually_reviewed_on"]')
                        require(not im["image_distributed_in_repository"], 'not im["image_distributed_in_repository"]')
                else:
                    require(check["classification"] == "historical-author-text-web-transcription", 'check["classification"] == "historical-author-text-web-transcription"')
                    require(check["editions"] and snapshots and check["publication_information_as_reported"], 'check["editions"] and snapshots and check["publication_information_as_reported"]')
            earliest = claim.get("earliest_combination_check")
            if earliest:
                require(earliest["currently_verified_early_version_id"] in vids, 'earliest["currently_verified_early_version_id"] in vids')
                require(set(earliest["stanza_mapping"]) <= set(range(1, 7)), 'set(earliest["stanza_mapping"]) <= set(range(1, 7))')
                require((ROOT / earliest["roadmap_path"]).is_file(), '(ROOT / earliest["roadmap_path"]).is_file()')
                if earliest["status"] == "todo":
                    require(not earliest["global_first_adopter_verified"], 'not earliest["global_first_adopter_verified"]')
        selection = claim.get("kots_selection_followup")
        if selection:
            require((ROOT / selection["report_path"]).is_file(), '(ROOT / selection["report_path"]).is_file()')
            require(selection["selection_vs_iskra_claim_distinguished"], 'selection["selection_vs_iskra_claim_distinguished"]')
            require(not selection["global_first_adopter_verified"], 'not selection["global_first_adopter_verified"]')
            require(not selection["claim_transmission_to_zhang_guangnian_established"], 'not selection["claim_transmission_to_zhang_guangnian_established"]')
            journal = next(c for c in claim["related_text_checks"] if c["source_id"] == "sovmusic-dreyden-1962")
            article_ids = journal["article_image_item_ids"]
            require(article_ids == list(range(66, 81)), 'article_ids == list(range(66, 81))')
            require(journal["article_printed_pages"] == list(range(62, 77)), 'journal["article_printed_pages"] == list(range(62, 77))')
            require(journal["kots_first_person_selection_quotation_found"], 'journal["kots_first_person_selection_quotation_found"]')
            require(not journal["three_stanza_selection_statement_found"], 'not journal["three_stanza_selection_statement_found"]')
            require(not journal["direct_personal_selection_evidence_found"], 'not journal["direct_personal_selection_evidence_found"]')
            for evidence in selection["pdf_checks"]:
                require(evidence["source_id"] in source_ids and evidence["bytes"] > 0, 'evidence["source_id"] in source_ids and evidence["bytes"] > 0')
                require(re.fullmatch(r"[0-9a-f]{64}", evidence["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", evidence["sha256"])')
                require(re.fullmatch(r"[0-9a-f]{40}", evidence["sha1"]), 're.fullmatch(r"[0-9a-f]{40}", evidence["sha1"])')
                require(all(1 <= page <= evidence["pages"] for page in evidence["visually_reviewed_pdf_pages"]), 'all(1 <= page <= evidence["pages"] for page in evidence["visually_reviewed_pdf_pages"])')
                require(all(int(page) in evidence["visually_reviewed_pdf_pages"] and printed > 0 for page, printed in evidence["page_mapping"].items()), 'all(int(page) in evidence["visually_reviewed_pdf_pages"] and printed > 0 for page, printed in evidence["page_mapping"].items())')
                require(not evidence["full_publication_visually_read"] and not evidence["pdf_distributed_in_repository"], 'not evidence["full_publication_visually_read"] and not evidence["pdf_distributed_in_repository"]')
                require(not evidence["counts_as_new_lyric_identity"] and not evidence["counts_as_new_lyric_full_text"], 'not evidence["counts_as_new_lyric_identity"] and not evidence["counts_as_new_lyric_full_text"]')
                for im in evidence["embedded_images"]:
                    require(im["pdf_page"] in evidence["visually_reviewed_pdf_pages"], 'im["pdf_page"] in evidence["visually_reviewed_pdf_pages"]')
                    require(im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0, 'im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0')
                    require(re.fullmatch(r"[0-9a-f]{64}", im["sha256"]) and not im["image_distributed_in_repository"], 're.fullmatch(r"[0-9a-f]{64}", im["sha256"]) and not im["image_distributed_in_repository"]')
            dedication = selection["kots_1940_dedication"]
            require(dedication["source_id"] == journal["source_id"], 'dedication["source_id"] == journal["source_id"]')
            image = next(im for im in journal["images"] if im["archive_item_id"] == dedication["archive_item_id"])
            require(image["printed_page"] == dedication["printed_page"] == 66, 'image["printed_page"] == dedication["printed_page"] == 66')
            require(dedication["date_as_seen"] == "1940-02-23", 'dedication["date_as_seen"] == "1940-02-23"')
            require(not dedication["same_copy_as_litfund_bulushev_dedication"], 'not dedication["same_copy_as_litfund_bulushev_dedication"]')
            require(not dedication["underlying_original_physical_copy_obtained"], 'not dedication["underlying_original_physical_copy_obtained"]')
            for lead in selection["earlier_self_account_leads"]:
                require(lead["locator_source_id" if "locator_source_id" in lead else "start_locator_source_id"] in source_ids, 'lead["locator_source_id" if "locator_source_id" in lead else "start_locator_source_id"] in source_ids')
                require(not lead["full_target_text_acquired"], 'not lead["full_target_text_acquired"]')
            for evidence in selection["snapshots"]:
                require(evidence["source_id"] in source_ids and evidence["snapshot_bytes"] > 0, 'evidence["source_id"] in source_ids and evidence["snapshot_bytes"] > 0')
                require(re.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", evidence["snapshot_sha256"])')
                require(not evidence["snapshot_distributed_in_repository"], 'not evidence["snapshot_distributed_in_repository"]')
        followup = claim.get("source_trail_followup")
        if followup:
            require((ROOT / followup["report_path"]).is_file(), '(ROOT / followup["report_path"]).is_file()')
            for snapshot_evidence in followup["snapshots"]:
                require(snapshot_evidence["source_id"] in source_ids, 'snapshot_evidence["source_id"] in source_ids')
                require(snapshot_evidence["snapshot_bytes"] > 0, 'snapshot_evidence["snapshot_bytes"] > 0')
                require(re.fullmatch(r"[0-9a-f]{64}", snapshot_evidence["snapshot_sha256"]), 're.fullmatch(r"[0-9a-f]{64}", snapshot_evidence["snapshot_sha256"])')
                require(not snapshot_evidence["snapshot_distributed_in_repository"], 'not snapshot_evidence["snapshot_distributed_in_repository"]')
            reprint = followup.get("reprint_check_2022")
            if reprint:
                require(reprint["source_id"] == book_snapshot["source_id"], 'reprint["source_id"] == book_snapshot["source_id"]')
                require(reprint["sha256"] == book_snapshot["source_pdf_sha256"], 'reprint["sha256"] == book_snapshot["source_pdf_sha256"]')
                require(reprint["bytes"] == book_snapshot["source_pdf_bytes"], 'reprint["bytes"] == book_snapshot["source_pdf_bytes"]')
                require(reprint["pages"] == book_snapshot["source_pdf_pages"], 'reprint["pages"] == book_snapshot["source_pdf_pages"]')
                require(reprint["classification"] == "modern-retypeset-reprint-of-historical-article", 'reprint["classification"] == "modern-retypeset-reprint-of-historical-article"')
                require(reprint["full_reprinted_article_visually_read"], 'reprint["full_reprinted_article_visually_read"]')
                require(not reprint["original_1930_article_facsimile_obtained"], 'not reprint["original_1930_article_facsimile_obtained"]')
                require(not reprint["pdf_distributed_in_repository"], 'not reprint["pdf_distributed_in_repository"]')
                require(not reprint["counts_as_new_lyric_identity"] and not reprint["counts_as_new_lyric_full_text"], 'not reprint["counts_as_new_lyric_identity"] and not reprint["counts_as_new_lyric_full_text"]')
                start, end = reprint["book_printed_page_range"]
                pdf_pages = [page + offset for page in range(start, end + 1)]
                require(reprint["visually_reviewed_pdf_pages"] == pdf_pages, 'reprint["visually_reviewed_pdf_pages"] == pdf_pages')
                require([im["pdf_page"] for im in reprint["embedded_images"]] == pdf_pages, '[im["pdf_page"] for im in reprint["embedded_images"]] == pdf_pages')
                for im in reprint["embedded_images"]:
                    require(im["pdf_page"] == im["book_page"] + offset, 'im["pdf_page"] == im["book_page"] + offset')
                    require(im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0, 'im["bytes"] > 0 and im["width"] > 0 and im["height"] > 0')
                    require(re.fullmatch(r"[0-9a-f]{64}", im["sha256"]), 're.fullmatch(r"[0-9a-f]{64}", im["sha256"])')
                    require(not im["image_distributed_in_repository"], 'not im["image_distributed_in_repository"]')
                for excerpt in reprint["lyric_excerpts"]:
                    require(1 <= excerpt["french_stanza"] <= 6, '1 <= excerpt["french_stanza"] <= 6')
                    require(set(excerpt["french_lines_in_stanza"]) <= set(range(1, 9)), 'set(excerpt["french_lines_in_stanza"]) <= set(range(1, 9))')
                    require(all(start <= page <= end for page in excerpt["book_pages"]), 'all(start <= page <= end for page in excerpt["book_pages"])')
                reads = book_snapshot["additional_third_section_reads"]
                matching = [r for r in reads if r["publication_check_record"] == str(p.relative_to(ROOT))]
                require(len(matching) == 1 and matching[0]["pdf_pages"] == pdf_pages, 'len(matching) == 1 and matching[0]["pdf_pages"] == pdf_pages')
                require(matching[0]["book_printed_pages"] == list(range(start, end + 1)), 'matching[0]["book_printed_pages"] == list(range(start, end + 1))')
                original_lead = next(r for r in followup["leads"] if r["id"] == "sun-xinwenyi-1930")
                require(not original_lead["full_target_text_acquired"] and original_lead["reprint_text_visually_read"], 'not original_lead["full_target_text_acquired"] and original_lead["reprint_text_visually_read"]')
        require(claim["relation_to_kots_1902"]["version_id"] in vids, 'claim["relation_to_kots_1902"]["version_id"] in vids')
    # Local Markdown paths: allow parentheses inside normal link destinations.
    missing = []
    for p in ROOT.rglob("*.md"):
        markdown = p.read_text(encoding="utf-8")
        require(len(re.findall(r'^# .+', markdown, re.M)) == 1, f'Expected exactly one document title: {p.relative_to(ROOT)}')
        require(len(re.findall(r'^```', markdown, re.M)) % 2 == 0, f'Unclosed code fence: {p.relative_to(ROOT)}')
        columns = None
        in_code = False
        for line in markdown.splitlines():
            if line.startswith('```'):
                in_code = not in_code
            if not in_code and line.startswith('|') and line.endswith('|'):
                count = len(re.split(r'(?<!\\)\|', line)) - 2
                require(columns in {None, count}, f'Inconsistent Markdown table columns: {p.relative_to(ROOT)}: {line}')
                columns = count
            else:
                columns = None
        for target in re.findall(r'\]\(([^)\s]+)\)', markdown):
            if urlparse(target).scheme or target.startswith("#"):
                continue
            path = unquote(target.split("#",1)[0])
            if path and not (p.parent / path).exists():
                missing.append((str(p.relative_to(ROOT)),target))
    require(not missing, f"Broken local links: {missing}")
    en = (ROOT / "lyrics/en/en-kerr-1900.md").read_text(encoding="utf-8")
    require("(Alternate chorus)" not in en, '"(Alternate chorus)" not in en')
    zh = (ROOT / "lyrics/zh/zh-qu-1923.md").read_text(encoding="utf-8")
    require(zh.count("起來，受人污辱咒罵的！") == 1 and zh.count("人類方重興！") == 6, 'zh.count("起來，受人污辱咒罵的！") == 1 and zh.count("人類方重興！") == 6')
    require("✽✽✽" in zh, '"✽✽✽" in zh')
    print(f"PASS: {len(entries)} AWS discovery entries; {snapshot['lyric_blocks']} source lyric blocks accounted for; {len(book_entries)} book source entries ({len(reviewed)} headers reviewed); {len(versions)} identity records; {len(listed_files)} admitted texts; CSV, embedded catalogue, book index and local links consistent.")


if __name__ == "__main__":
    main()
