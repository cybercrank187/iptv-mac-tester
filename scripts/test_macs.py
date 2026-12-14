#!/usr/bin/env python3
"""
IPTV MAC/Portal Tester - echter Stalker/Ministra Handshake-Test.
Laeuft serverseitig (lokal oder in GitHub Actions) - keine Browser-Limits (CORS/Mixed-Content).

Parst mehrere Eingabeformate automatisch:
  1) Block-Format (z.B. IPTV Scanner Framework "Hits" Dateien):
       Portal: http://host
       Port: 8080
       MAC: 00:1A:79:XX:XX:XX
       Laufzeit: ... 102 Tage
       ----------------------------------------
  2) Einfach-Format:
       http://host:port
       00:1A:79:XX:XX:XX
       00:1A:79:YY:YY:YY
  3) Freitext mit einer Portal-URL und einer oder mehreren MAC-Adressen.

Testet jeden Eintrag per echtem Stalker-Handshake (portal.php) und meldet
nur Eintraege, bei denen das Portal ein gueltiges Profil fuer die MAC liefert.
"""

import re
import sys
import os
import json
import time
import random
import hashlib
import shutil
import subprocess
import argparse
import tempfile
from contextlib import nullcontext
from dataclasses import dataclass, asdict
from urllib.parse import urlparse, urlunparse
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

STB_USER_AGENT = (
    "Mozilla/5.0 (QtEmbedded; U; Linux; C) AppleWebKit/533.3 "
    "(KHTML, like Gecko) MAG200 stbapp ver: 2 rev: 250 Safari/533.3"
)
TIMEOUT = 10
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 2
THUMBNAIL_TIMEOUT_SECONDS = 20
BLACK_FRAME_THRESHOLD = 24
BLACK_FRAME_PERCENT = 98
NORMAL_CANDIDATES = 3
INTENSIVE_CANDIDATES = 15
MAC_PATTERN = re.compile(
    r"(?<![0-9A-Za-z:])(?:"
    r"(?:[0-9A-Fa-f]{1,2}:){5}[0-9A-Fa-f]{1,2}"
    r"|(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2}"
    r")(?![0-9A-Za-z:])"
)
URL_PATTERN = re.compile(r"https?://[^\s<>\"'|]+", re.IGNORECASE)
PORTAL_LABEL_PATTERN = re.compile(
    r"\bportal(?:\s*[- ]?\s*(?:url|adresse|link))?\s*[:=]\s*(https?://[^\s<>\"'|]+)",
    re.IGNORECASE,
)
STRUCTURE_LABEL_PATTERN = re.compile(
    r"\b(?:portal|mac|server|host|url|link|playlist|port|status|expiry|expires)\b",
    re.IGNORECASE,
)


def _spread_indices(n: int, count: int) -> list[int]:
    """Liefert bis zu 'count' moeglichst gleichmaessig verteilte Indizes aus
    range(1, n) (Index 0 wird bewusst uebersprungen - oft ein Marken-Intro)."""
    if n <= 1:
        return [0]
    pool = list(range(1, n))
    if len(pool) <= count:
        return pool
    step = len(pool) / count
    return sorted({pool[int(i * step)] for i in range(count)})


@dataclass
class MacEntry:
    portal: str
    mac: str
    runtime_days: int = 0


def _normalize_mac(value: str) -> str | None:
    octets = value.replace("-", ":").split(":")
    if len(octets) != 6 or any(not re.fullmatch(r"[0-9A-Fa-f]{1,2}", octet) for octet in octets):
        return None
    return ":".join(octet.zfill(2).upper() for octet in octets)


def _extract_urls(text: str) -> tuple[list[str], list[str]]:
    urls = []
    labeled_urls = []
    for match in URL_PATTERN.finditer(text):
        url = match.group().rstrip(".,;:!?)]}>").rstrip("/")
        try:
            parsed = urlparse(url)
            if not parsed.hostname or (parsed.port is not None and not 0 < parsed.port <= 65535):
                continue
        except ValueError:
            continue
        urls.append(url)
        if re.search(r"\bportal(?:\s*[- ]?\s*(?:url|adresse|link))?\s*[:=]\s*$",
                     text[:match.start()], re.IGNORECASE):
            labeled_urls.append(url)
    return urls, labeled_urls


def describe_input_format(text: str) -> dict[str, int]:
    urls, labeled_urls = _extract_urls(text)
    return {
        "macs": sum(1 for _ in MAC_PATTERN.finditer(text)),
        "urls": len(urls),
        "distinct_urls": len(set(urls)),
        "labeled_portals": len(set(labeled_urls)),
        "lines": len(text.splitlines()),
    }


def describe_input_structure(text: str) -> dict:
    """Beschreibt relevante Zeilen ohne Adressen, Zugangsdaten oder Freitext."""
    url_ids = {}
    host_ids = {}
    mac_ids = {}
    lines = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        events = []
        url_matches = list(URL_PATTERN.finditer(line))
        mac_matches = list(MAC_PATTERN.finditer(line))
        for match in url_matches:
            urls, _ = _extract_urls(match.group())
            if not urls:
                continue
            url = urls[0]
            parsed = urlparse(url)
            host = (parsed.hostname.lower(), parsed.port)
            url_id = url_ids.setdefault(url, len(url_ids) + 1)
            host_id = host_ids.setdefault(host, len(host_ids) + 1)
            events.append((match.start(), f"url{url_id}@host{host_id}"))
        for match in mac_matches:
            mac = _normalize_mac(match.group())
            mac_id = mac_ids.setdefault(mac, len(mac_ids) + 1)
            events.append((match.start(), f"mac{mac_id}"))
        if not events:
            continue
        for match in STRUCTURE_LABEL_PATTERN.finditer(line):
            if not any(item.start() <= match.start() < item.end()
                       for item in url_matches + mac_matches):
                events.append((match.start(), match.group().lower()))
        lines.append({"line": line_number, "events": [value for _, value in sorted(events)]})
    return {"lines": lines[:200], "omitted_lines": max(0, len(lines) - 200)}


def parse_input(text: str) -> list[MacEntry]:
    """Erkennt strukturierte Listen und Freitext mit eindeutiger Portal-URL."""
    mac_matches = list(MAC_PATTERN.finditer(text))
    if not mac_matches:
        return []

    pipe_entries = _parse_pipe_format(text)
    if (len(pipe_entries) == len(mac_matches)
            and all(not any(char.isspace() for char in entry.portal) for entry in pipe_entries)):
        return pipe_entries

    section_entries = _parse_labeled_sections(text)
    if section_entries is not None:
        return section_entries

    if re.search(r"(?m)^\s*Portal:", text) and re.search(r"(?m)^\s*MAC:", text):
        block_entries = _parse_block_format(text)
        if len(block_entries) == len(mac_matches):
            return block_entries

    urls, labeled_urls = _extract_urls(text)
    distinct_urls = list(dict.fromkeys(urls))
    if not distinct_urls:
        return _parse_simple_format(text)
    if len(distinct_urls) > 1:
        distinct_urls = list(dict.fromkeys(labeled_urls))
        if len(distinct_urls) != 1:
            return []

    return [
        MacEntry(portal=distinct_urls[0], mac=mac)
        for match in mac_matches
        if (mac := _normalize_mac(match.group()))
    ]


def _macs_outside_urls(text: str) -> list[re.Match]:
    url_matches = list(URL_PATTERN.finditer(text))
    return [
        match for match in MAC_PATTERN.finditer(text)
        if not any(url.start() <= match.start() < url.end() for url in url_matches)
    ]


def _parse_labeled_sections(text: str) -> list[MacEntry] | None:
    urls = list(URL_PATTERN.finditer(text))
    portals = []
    url_index = 0
    for match in PORTAL_LABEL_PATTERN.finditer(text):
        while url_index < len(urls) and urls[url_index].end() <= match.start():
            url_index += 1
        if url_index == len(urls) or match.start() < urls[url_index].start():
            portals.append(match)
    if len(portals) < 2:
        return None
    if _macs_outside_urls(text[:portals[0].start()]):
        return []

    entries = []
    for index, portal in enumerate(portals):
        end = portals[index + 1].start() if index + 1 < len(portals) else len(text)
        section = text[portal.start():end]
        section_macs = _macs_outside_urls(section)
        section_entries = _parse_block_format(section)
        if not section_macs or len(section_entries) != len(section_macs):
            return []
        entries.extend(section_entries)
    return entries


def _parse_pipe_format(text: str) -> list[MacEntry]:
    entries = []
    for line in text.splitlines():
        parts = [part.strip() for part in line.split("|")]
        if len(parts) < 2:
            continue
        mac = _normalize_mac(parts[0])
        if not mac:
            continue
        portal = parts[1].rstrip("/")
        runtime_days = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        entries.append(MacEntry(
            portal=portal,
            mac=mac,
            runtime_days=runtime_days,
        ))
    return entries


def _parse_block_format(text: str) -> list[MacEntry]:
    entries = []
    blocks = re.split(r"-{5,}", text)
    for block in blocks:
        portal_m = re.search(
            r"\bportal(?:\s*[- ]?\s*(?:url|adresse|link))?\s*[:=]\s*(\S+)",
            block, re.IGNORECASE,
        )
        port_m = re.search(r"\bPort:\s*(\d+)", block, re.IGNORECASE)
        url_matches = list(URL_PATTERN.finditer(block))
        mac_matches = (
            match for match in re.finditer(
                r"\bMAC\s*[:=]\s*(" + MAC_PATTERN.pattern + r")",
                block, re.IGNORECASE,
            )
            if not any(url.start() <= match.start() < url.end() for url in url_matches)
        )
        runtime_m = re.search(r"Laufzeit:.*?(\d+)\s*Tage", block, re.IGNORECASE)

        if not portal_m:
            continue

        portal = portal_m.group(1).rstrip(".,;:!?)]}>").rstrip("/")
        parsed_portal = urlparse(portal)
        try:
            existing_port = parsed_portal.port
        except ValueError:
            continue
        port = port_m.group(1) if port_m else ("80" if parsed_portal.scheme.lower() == "http" else None)
        if port and existing_port is None and parsed_portal.netloc:
            portal = urlunparse(parsed_portal._replace(netloc=f"{parsed_portal.netloc}:{port}"))

        for mac_match in mac_matches:
            mac = _normalize_mac(mac_match.group(1))
            if mac:
                entries.append(MacEntry(
                    portal=portal,
                    mac=mac,
                    runtime_days=int(runtime_m.group(1)) if runtime_m else 0,
                ))
    return entries


def _parse_simple_format(text: str) -> list[MacEntry]:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
        return []

    portal = ""
    mac_lines = lines
    first_line_url = urlparse(lines[0])
    if first_line_url.scheme.lower() in {"http", "https"} and first_line_url.netloc:
        portal = lines[0].rstrip("/")
        mac_lines = lines[1:]

    entries = []
    for line in mac_lines:
        mac_m = re.match(r"((?:[0-9A-Fa-f]{1,2}:){5}[0-9A-Fa-f]{1,2})", line)
        if mac_m:
            mac = _normalize_mac(mac_m.group(1))
            if mac:
                entries.append(MacEntry(portal=portal, mac=mac))
    return entries


def _request_with_retry(session, url, params):
    """GET mit Retry bei 503 (Rate-Limit/Anti-Scan-Schutz der Portale)."""
    last_exc = None
    for attempt in range(MAX_RETRIES):
        try:
            resp = session.get(url, params=params, timeout=TIMEOUT)
            if resp.status_code == 503:
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
                continue
            resp.raise_for_status()
            return resp
        except requests.exceptions.ConnectionError as e:
            last_exc = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
        except requests.exceptions.HTTPError as e:
            raise e
    if last_exc:
        raise last_exc
    raise requests.exceptions.HTTPError(f"503 nach {MAX_RETRIES} Versuchen: {url}")


def resolve_stream_url(session, portal: str, channel_cmd: str) -> str | None:
    """Loest per create_link eine abspielbare Stream-URL auf."""
    link_resp = _request_with_retry(
        session, f"{portal}/portal.php",
        {"type": "itv", "action": "create_link", "cmd": channel_cmd, "JsHttpRequest": "1-xml"},
    )
    stream_cmd = link_resp.json().get("js", {}).get("cmd", "")
    stream_url = stream_cmd[len("ffmpeg "):] if stream_cmd.startswith("ffmpeg ") else stream_cmd
    if not stream_url.startswith(("http://", "https://")):
        return None
    if any(marker in stream_url.lower() for marker in ("/intro/", "/brand/", "bumper")):
        return None
    return stream_url


def thumbnail_is_black(path: str) -> bool:
    """Prueft, ob mindestens 98 Prozent des Bildes nahezu schwarz sind."""
    proc = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "info", "-i", path,
            "-vf", f"blackframe=amount=0:threshold={BLACK_FRAME_THRESHOLD}",
            "-frames:v", "1", "-f", "null", "-",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        timeout=THUMBNAIL_TIMEOUT_SECONDS,
    )
    stderr = proc.stderr.decode("utf-8", errors="replace")
    match = re.search(r"\bframe:0 pblack:(\d+)\b", stderr)
    if proc.returncode != 0 or not match:
        raise ValueError("Schwarzbildpruefung fehlgeschlagen")
    return int(match.group(1)) >= BLACK_FRAME_PERCENT


def capture_thumbnail(session, portal: str, mac: str, channel_cmd: str, thumb_dir: str) -> str | None:
    """Loest die Stream-URL auf und prueft ein mit ffmpeg erzeugtes Frame."""
    try:
        stream_url = resolve_stream_url(session, portal, channel_cmd)
        if not stream_url:
            return None

        filename = hashlib.sha256(f"{portal}|{mac}".encode()).hexdigest()[:16] + ".jpg"
        out_path = os.path.join(thumb_dir, filename)

        # Viele Stalker-Portale haben Hotlink-Schutz auf dem eigentlichen
        # Medien-Request: ohne passenden Referer/Authorization liefert die
        # CDN ein Platzhalterbild mit HTTP 200 statt echtem Content. Daher
        # dieselben Session-Header (Cookie + Bearer-Token) wie bei der
        # API plus Referer auf das Portal mitschicken.
        auth = session.headers.get("Authorization", "")
        headers_lines = [
            f"Cookie: mac={mac}; stb_lang=en; timezone=Europe/Berlin",
            f"Referer: {portal}/c/",
        ]
        if auth:
            headers_lines.append(f"Authorization: {auth}")
        headers_blob = "\r\n".join(headers_lines) + "\r\n"

        cmd = [
            "ffmpeg", "-y",
            "-user_agent", STB_USER_AGENT,
            "-headers", headers_blob,
            "-rw_timeout", "10000000",
            "-i", stream_url,
            "-ss", "3",
            "-frames:v", "1",
            "-q:v", "4",
            out_path,
        ]
        proc = subprocess.run(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            timeout=THUMBNAIL_TIMEOUT_SECONDS,
        )
        out_size = os.path.getsize(out_path) if os.path.exists(out_path) else 0
        stderr_tail = proc.stderr.decode("utf-8", errors="replace")[-400:] if proc.stderr else ""
        print(f"    [thumbnail] {mac}: stream_url={stream_url!r} ffmpeg_rc={proc.returncode} "
              f"out_size={out_size} stderr_tail={stderr_tail!r}")

        if proc.returncode == 0 and out_size > 0:
            if thumbnail_is_black(out_path):
                print(f"    [thumbnail] {mac}: Bild nahezu vollstaendig schwarz")
                return None
            return f"thumbnails/{filename}"
        return None

    except (subprocess.TimeoutExpired, requests.RequestException, ValueError, json.JSONDecodeError, OSError) as e:
        print(f"    [thumbnail] {mac}: Ausnahme {type(e).__name__}: {e}")
        return None


def test_mac(
    entry: MacEntry,
    thumb_dir: str | None = None,
    intensive: bool = False,
    stream_only: bool = False,
) -> dict:
    """Echter Stalker-Handshake: Token holen, dann Profil + Kanaele abrufen."""
    result = {**asdict(entry), "working": False, "reason": ""}

    if not entry.portal:
        result["reason"] = "keine Portal-URL"
        return result

    session = requests.Session()
    session.headers.update({
        "User-Agent": STB_USER_AGENT,
        "Cookie": f"mac={entry.mac}; stb_lang=en; timezone=Europe/Berlin",
    })

    try:
        hs = _request_with_retry(
            session, f"{entry.portal}/portal.php",
            {"type": "stb", "action": "handshake", "token": "", "JsHttpRequest": "1-xml"},
        )
        token = hs.json().get("js", {}).get("token")
        if not token:
            result["reason"] = "kein Token im Handshake"
            return result

        session.headers.update({"Authorization": f"Bearer {token}"})

        prof = _request_with_retry(
            session, f"{entry.portal}/portal.php",
            {"type": "stb", "action": "get_profile", "JsHttpRequest": "1-xml"},
        )
        profile = prof.json().get("js", {})

        if not profile or profile.get("block_msg"):
            result["reason"] = f"Profil blockiert: {profile.get('block_msg', 'kein Profil')}"
            return result

        # Zweite Pruefung: hat der Account ueberhaupt Kanaele?
        # (ein gueltiges Profil kann trotzdem ein leeres/abgelaufenes Abo haben)
        chans = _request_with_retry(
            session, f"{entry.portal}/portal.php",
            {"type": "itv", "action": "get_all_channels", "JsHttpRequest": "1-xml"},
        )
        channel_data = chans.json().get("js", {}).get("data", [])

        if not channel_data:
            result["reason"] = "Profil gueltig, aber keine Kanaele (Abo leer/abgelaufen)"
            return result

        result["channel_count"] = len(channel_data)

        if not thumb_dir:
            if stream_only:
                count = INTENSIVE_CANDIDATES if intensive else NORMAL_CANDIDATES
                for idx in _spread_indices(len(channel_data), count):
                    cmd = channel_data[idx].get("cmd", "")
                    if cmd and resolve_stream_url(session, entry.portal, cmd):
                        result["working"] = True
                        result["reason"] = f"OK - {len(channel_data)} Kanaele, Stream-Link bestaetigt"
                        return result
                result["reason"] = (
                    f"Kanalliste vorhanden ({len(channel_data)}), aber kein gueltiger Stream-Link"
                )
                return result

            # Fallback ohne ffmpeg verfuegbar: Kanalliste ist das einzige Kriterium.
            result["working"] = True
            result["reason"] = f"OK - {len(channel_data)} Kanaele verfuegbar"
            return result

        # Dritte, strengste Pruefung: mindestens EIN Kanal muss wirklich
        # abspielbar sein (echter Bildbeweis). Manche Accounts zeigen eine
        # volle Kanalliste, liefern aber auf keinem Kanal echten Stream-Zugriff
        # (401 bei create_link/CDN) - das zaehlt NICHT als funktionierend.
        # Normalmodus: 3 gestreute Versuche (Standard, schnell, reicht meist).
        # --intensive: 15 gestreute Versuche fuer gezielte Tiefenpruefung.
        count = INTENSIVE_CANDIDATES if intensive else NORMAL_CANDIDATES
        candidate_indices = _spread_indices(len(channel_data), count)
        for idx in candidate_indices:
            cmd = channel_data[idx].get("cmd", "")
            if not cmd:
                continue
            thumbnail = capture_thumbnail(session, entry.portal, entry.mac, cmd, thumb_dir)
            if thumbnail:
                result["thumbnail"] = thumbnail
                result["working"] = True
                result["reason"] = f"OK - {len(channel_data)} Kanaele, Stream bestaetigt abspielbar"
                return result

        result["reason"] = f"Kanalliste vorhanden ({len(channel_data)}), aber kein Kanal tatsaechlich abspielbar"
        return result

    except requests.exceptions.ConnectionError:
        result["reason"] = "Server nicht erreichbar"
    except requests.exceptions.Timeout:
        result["reason"] = "Timeout"
    except (ValueError, json.JSONDecodeError):
        result["reason"] = "ungueltige Antwort (kein JSON)"
    except Exception as e:
        result["reason"] = f"Fehler: {e}"

    return result


def redact(entry: dict) -> dict:
    """Entfernt die 'playlist'-URL (enthaelt Klartext username/password) vor
    jeder Veroeffentlichung. Oeffentliche Ergebnisse enthalten nur MAC,
    Portal, Laufzeit und Kanalanzahl - ein Stalker/MAG-Player baut die
    eigentliche Stream-URL ohnehin selbst per Handshake aus MAC+Portal."""
    return {k: v for k, v in entry.items() if k != "playlist"}


def write_pool_files(output_dir: str, pool_list: list[dict]) -> None:
    os.makedirs(output_dir, exist_ok=True)
    with open(os.path.join(output_dir, "pool.json"), "w", encoding="utf-8") as f:
        json.dump(pool_list, f, indent=2, ensure_ascii=False)
    with open(os.path.join(output_dir, "pool.txt"), "w", encoding="utf-8") as f:
        for r in pool_list:
            f.write(f"{r['mac']}|{r['portal']}|{r['runtime_days']}\n")

    shuffled = pool_list.copy()
    random.shuffle(shuffled)
    with open(os.path.join(output_dir, "working_shuffled.json"), "w", encoding="utf-8") as f:
        json.dump(shuffled, f, indent=2, ensure_ascii=False)
    for n in (10, 50, 100):
        sample = shuffled[:n]
        with open(os.path.join(output_dir, f"working_sample_{n}.json"), "w", encoding="utf-8") as f:
            json.dump(sample, f, indent=2, ensure_ascii=False)
        with open(os.path.join(output_dir, f"working_sample_{n}.txt"), "w", encoding="utf-8") as f:
            for r in sample:
                f.write(f"{r['mac']}|{r['portal']}|{r['runtime_days']}\n")


def reuse_results(entries: list[MacEntry], result_files: list[str], thumb_dir: str) -> list[dict]:
    cached = {}
    for result_file in result_files:
        with open(result_file, "r", encoding="utf-8") as f:
            for result in json.load(f):
                key = (result["mac"], result["portal"], result["runtime_days"])
                if key not in cached:
                    cached[key] = (result, os.path.dirname(result_file))

    results = []
    for entry in entries:
        key = (entry.mac, entry.portal, entry.runtime_days)
        if key not in cached:
            raise ValueError(f"Testergebnis fehlt fuer {entry.mac} ({entry.portal})")
        result, source_dir = cached[key]
        if result.get("thumbnail"):
            thumbnail = result["thumbnail"]
            if not re.fullmatch(r"thumbnails/[a-f0-9]{16}\.jpg", thumbnail):
                raise ValueError(f"Ungueltiger Thumbnail-Pfad: {thumbnail}")
            shutil.copyfile(os.path.join(source_dir, thumbnail),
                            os.path.join(thumb_dir, os.path.basename(thumbnail)))
        results.append(result)
    return results


def write_progress(path: str, tested: int, total: int, started: float) -> None:
    temporary_path = f"{path}.tmp"
    with open(temporary_path, "w", encoding="utf-8") as f:
        json.dump({
            "tested": tested,
            "total": total,
            "elapsedSeconds": max(0, time.monotonic() - started),
            "startedMonotonic": started,
        }, f)
    os.replace(temporary_path, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_path", nargs="?", default=None,
                     help="Datei ODER Verzeichnis mit Listen (Block- oder Einfach-Format). "
                          "Bei --recheck-pool nicht noetig.")
    ap.add_argument("-o", "--output", default="results", help="Output-Verzeichnis")
    ap.add_argument("-w", "--workers", type=int, default=5, help="Parallele Tests (niedrig halten wg. Rate-Limits)")
    ap.add_argument("--reuse-results-file", action="append", default=[],
                    help="Vorhandene all_results.json-Datei fuer diesen Lauf wiederverwenden (mehrfach moeglich).")
    ap.add_argument("--progress-file", help="Fortschritt atomar als JSON in diese Datei schreiben.")
    ap.add_argument("--no-thumbnails", action="store_true",
                     help="Stream-Links pruefen, aber keine Bilder aufnehmen.")
    ap.add_argument("--discard-thumbnails", action="store_true",
                     help="Bilder nur temporaer fuer den Sichttest verwenden.")
    ap.add_argument("--no-pool-update", action="store_true",
                     help="Testergebnisse ausgeben, ohne den gespeicherten Pool zu veraendern.")
    ap.add_argument("--limit", type=int, default=0, help="Nur erste N Eintraege testen (0 = alle)")
    ap.add_argument("--recheck-pool", action="store_true",
                     help="Statt neuer Liste: alle vorhandenen Pool-Eintraege erneut testen "
                          "und nicht mehr funktionierende sofort aus dem Pool entfernen.")
    ap.add_argument("--intensive", action="store_true",
                     help=f"Tiefenpruefung: {INTENSIVE_CANDIDATES} statt {NORMAL_CANDIDATES} "
                          "gestreute Kanal-Kandidaten fuer den Sichttest probieren "
                          "(langsamer, aber findet mehr Treffer bei knappen Accounts).")
    args = ap.parse_args()

    if args.no_thumbnails:
        args.no_pool_update = True
    recheck_mode = args.recheck_pool
    if recheck_mode and (args.reuse_results_file or args.no_pool_update):
        ap.error("--reuse-results-file und --no-pool-update koennen nicht mit --recheck-pool kombiniert werden.")
    if args.discard_thumbnails and (args.no_thumbnails or args.reuse_results_file):
        ap.error("--discard-thumbnails kann nicht mit --no-thumbnails oder --reuse-results-file kombiniert werden.")
    pool_path = os.path.join(args.output, "pool.json")

    if recheck_mode:
        entries = []
        if os.path.exists(pool_path):
            with open(pool_path, "r", encoding="utf-8") as f:
                for stored in json.load(f):
                    entries.append(MacEntry(
                        portal=stored["portal"],
                        mac=stored["mac"],
                        runtime_days=stored.get("runtime_days", 0),
                    ))
    else:
        input_path = args.input_path
        if not input_path:
            print("Fehler: input_path erforderlich (ausser bei --recheck-pool).")
            sys.exit(1)
        texts = []
        if os.path.isdir(input_path):
            for fname in sorted(os.listdir(input_path)):
                if fname.endswith(".txt"):
                    with open(os.path.join(input_path, fname), "r", encoding="utf-8") as f:
                        texts.append(f.read())
        else:
            with open(input_path, "r", encoding="utf-8") as f:
                texts.append(f.read())

        entries = []
        for text in texts:
            entries.extend(parse_input(text))

    # Duplikate (gleiche MAC + Portal) entfernen
    seen = set()
    unique_entries = []
    for e in entries:
        key = (e.mac, e.portal)
        if key not in seen:
            seen.add(key)
            unique_entries.append(e)
    entries = unique_entries

    if args.limit:
        entries = entries[: args.limit]

    print(f"Geparst: {len(entries)} eindeutige Eintraege" + (" (Recheck-Modus)" if recheck_mode else ""))
    if not entries:
        if recheck_mode:
            print("Pool ist leer - nichts zu pruefen.")
            sys.exit(0)
        print("Keine Eintraege gefunden - Format pruefen.")
        for text in texts:
            print(f"Anonyme Formatdiagnose: {json.dumps(describe_input_format(text))}")
            print(f"Anonyme Eingabestruktur: {json.dumps(describe_input_structure(text))}")
        os.makedirs(args.output, exist_ok=True)
        with open(os.path.join(args.output, "working.json"), "w", encoding="utf-8") as f:
            json.dump([], f)
        with open(os.path.join(args.output, "working.txt"), "w", encoding="utf-8") as f:
            f.write("")
        with open(os.path.join(args.output, "all_results.json"), "w", encoding="utf-8") as f:
            json.dump([], f)
        sys.exit(0)

    thumb_dir = os.path.join(args.output, "thumbnails")
    os.makedirs(thumb_dir, exist_ok=True)
    if args.reuse_results_file:
        results = reuse_results(entries, args.reuse_results_file, thumb_dir)
        print(f"Vorhandene Testergebnisse wiederverwendet: {len(results)}")
    else:
        results = []
        started = time.monotonic()
        if args.progress_file:
            write_progress(args.progress_file, 0, len(entries), started)
        temporary_thumbs = tempfile.TemporaryDirectory() if args.discard_thumbnails else nullcontext(thumb_dir)
        with temporary_thumbs as test_thumb_dir, ThreadPoolExecutor(max_workers=args.workers) as ex:
            if args.no_thumbnails:
                futures = {
                    ex.submit(test_mac, e, None, args.intensive, True): e
                    for e in entries
                }
            else:
                futures = {
                    ex.submit(test_mac, e, test_thumb_dir, args.intensive): e
                    for e in entries
                }
            done = 0
            for fut in as_completed(futures):
                r = fut.result()
                if args.discard_thumbnails:
                    r.pop("thumbnail", None)
                results.append(r)
                done += 1
                if args.progress_file:
                    write_progress(args.progress_file, done, len(entries), started)
                status = "OK" if r["working"] else "---"
                print(f"[{done}/{len(entries)}] {status:3} {r['mac']} ({r['portal']}) - {r['reason']}")

    working = [r for r in results if r["working"]]

    os.makedirs(args.output, exist_ok=True)

    if args.no_pool_update:
        pool_list = []
        if os.path.exists(pool_path):
            with open(pool_path, "r", encoding="utf-8") as f:
                pool_list = json.load(f)
    elif recheck_mode:
        # Recheck: der Pool wird ERSETZT, nicht ergaenzt. Jeder Eintrag, der
        # diesmal nicht mehr funktioniert, fliegt sofort raus.
        removed = len(entries) - len(working)
        print(f"Recheck: {removed} MACs funktionieren nicht mehr und werden aus dem Pool entfernt.")
        pool_list = [redact(r) for r in working]
    else:
        # Kumulativer Pool: alle je bestaetigten MACs ueber alle Testlaeufe hinweg
        # (neuer Upload ergaenzt den Pool, statt alte Ergebnisse zu verwerfen).
        # Wird sofort redaktiert (ohne playlist/Klartext-Zugangsdaten), bevor
        # irgendetwas davon in eine Datei geschrieben wird, die ins (oeffentliche)
        # Repo committet wird.
        pool = {}
        if os.path.exists(pool_path):
            with open(pool_path, "r", encoding="utf-8") as f:
                for entry in json.load(f):
                    pool[(entry["mac"], entry["portal"])] = entry
        pool_working = (
            [entry for entry in working if entry.get("thumbnail") or entry.get("image_confirmed") is True]
            if args.reuse_results_file else working
        )
        for entry in pool_working:
            pool[(entry["mac"], entry["portal"])] = redact(entry)
        pool_list = list(pool.values())

    if not args.no_pool_update:
        write_pool_files(args.output, pool_list)

    working_public = [redact(r) for r in working]

    with open(os.path.join(args.output, "working.json"), "w", encoding="utf-8") as f:
        json.dump(working_public, f, indent=2, ensure_ascii=False)

    with open(os.path.join(args.output, "working.txt"), "w", encoding="utf-8") as f:
        for r in working_public:
            f.write(f"{r['mac']}|{r['portal']}|{r['runtime_days']}\n")

    # all_results enthaelt auch fehlgeschlagene Eintraege (fuer Debugging) -
    # ebenfalls redaktiert, da dies unter args.output (= oeffentlich/Pages) liegt.
    results_public = [redact(r) for r in results]
    with open(os.path.join(args.output, "all_results.json"), "w", encoding="utf-8") as f:
        json.dump(results_public, f, indent=2, ensure_ascii=False)

    with open(os.path.join(args.output, "last_run.json"), "w", encoding="utf-8") as f:
        import datetime
        json.dump({
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "total_tested": len(entries),
            "working": len(working),
            "pool_total": len(pool_list),
        }, f, indent=2)

    print(f"\n=== Dieser Lauf: {len(working)}/{len(entries)} funktionieren ===")
    print(f"=== Gesamter Pool: {len(pool_list)} bestaetigte MACs ===")
    print(f"Gespeichert in: {args.output}/pool.json, working.json, working_shuffled.json, working_sample_{{10,50,100}}.json")


if __name__ == "__main__":
    main()
