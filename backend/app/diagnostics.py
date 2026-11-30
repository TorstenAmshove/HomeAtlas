"""Live network checks the troubleshooting assistant can run, plus the plain-German explanation
of each result.

Every one of these ends up callable by the LLM (see tools.py), so the safety properties are part
of the design rather than an afterthought:

* No shell. Every external command goes through `create_subprocess_exec` with an argument list, so
  a hostname containing `;` or backticks is a hostname, not a command.
* Arguments are validated against a strict pattern before they reach a subprocess at all.
* Every check is read-only and bounded by a timeout -- nothing here reconfigures a device, logs
  in anywhere, or runs unbounded.
* Checks that open a TCP connection or fetch a page (`check_port`, `http_check`) refuse targets on
  the Docker host's loopback, link-local (cloud metadata) and unspecified/multicast addresses. With
  host networking, 127.0.0.1 is the host itself, including the backend's own loopback-only port;
  any role and the LLM can call these, so they must not become a way past nginx (SSRF). LAN
  addresses stay allowed -- checking the router's web interface is the point. Residual risk: a
  name that resolves differently between the check and the connection (DNS rebinding).

The `explanation` field on each result is what the UI and the chat actually show; a layperson
needs "der Router antwortet, aber das Internet dahinter nicht" rather than a packet-loss table.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import socket
import statistics
import time

import httpx

from . import netguard

# Hostnames, IPv4, and IPv6 literals -- deliberately no spaces, quotes, slashes or shell
# metacharacters. Anything else is rejected before a subprocess is spawned.
_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._:-]{0,251}[A-Za-z0-9])?$")


class DiagnosticError(ValueError):
    pass


class DiagnosticBusy(DiagnosticError):
    """An expensive check is already running (or too many are); the caller should retry later.
    A DiagnosticError subclass so tools.dispatch hands the message to the model unchanged."""


# At most one speed test at a time (it moves tens of MB); at most _MAX_TRACEROUTES traceroutes at
# once, counted across REST, chat and MCP. Checked and taken without an await in between.
_speedtest_lock = asyncio.Lock()
_MAX_TRACEROUTES = 2
_traceroute_slots = 0


def _text(value) -> str:
    """Arguments arrive untyped (REST `args`, LLM, MCP), so a name or URL may be any JSON value."""
    if value and not isinstance(value, str):
        raise DiagnosticError("Hostname, IP-Adresse oder URL muss als Text angegeben werden.")
    return (value or "").strip()


def _ensure_encodable(host: str) -> None:
    """`getaddrinfo` encodes names like this first; an empty or too long label ("a..b") raises a
    UnicodeError there, which is not an OSError."""
    try:
        host.encode("idna")
    except UnicodeError:
        raise DiagnosticError(f"'{host}' ist kein gültiger Hostname und keine gültige IP-Adresse.") from None


def _validate_host(host: str) -> str:
    host = _text(host)
    if not _HOST_RE.match(host):
        raise DiagnosticError(f"'{host}' ist kein gültiger Hostname und keine gültige IP-Adresse.")
    _ensure_encodable(host)
    return host


def _bounded_int(value, default: int, low: int, high: int, what: str) -> int:
    if value in (None, ""):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError) as exc:  # OverflowError: int(Infinity)
        raise DiagnosticError(f"'{value}' ist keine gültige Zahl für {what}.") from exc
    return max(low, min(high, number))


def _is_forbidden_address(address: str) -> bool:
    return netguard.is_forbidden_address(address)


async def _ensure_allowed_target(host: str) -> None:
    """Rejects a target that is, or resolves to, a forbidden address (see module docstring).
    Every address a name resolves to must be allowed, not just the first. Logic lives in netguard;
    the wrapper keeps the module-level name so tests can patch `_is_forbidden_address`."""
    try:
        await netguard.ensure_allowed_target(host, forbidden=_is_forbidden_address)
    except netguard.BlockedTarget:
        host = host.strip("[]")
        raise DiagnosticError(
            f"'{host}' zeigt auf den HomeAtlas-Server selbst oder eine interne Sonderadresse. "
            "Solche Ziele prüft HomeAtlas nicht; bitte die Adresse des Geräts im Heimnetz angeben."
        ) from None


def _validate_port(port: int) -> int:
    try:
        port = int(port)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DiagnosticError(f"'{port}' ist keine gültige Portnummer.") from exc
    if not 1 <= port <= 65535:
        raise DiagnosticError("Portnummern liegen zwischen 1 und 65535.")
    return port


async def _run(args: list[str], timeout: float) -> tuple[int, str]:
    if shutil.which(args[0]) is None:
        return 127, f"Das Programm '{args[0]}' ist im Container nicht installiert."
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
    except OSError as exc:
        return 127, str(exc)
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 124, "Zeitüberschreitung -- das Gerät hat nicht rechtzeitig geantwortet."
    return proc.returncode or 0, stdout.decode("utf-8", "replace")


# ---------------------------------------------------------------------------------------------

async def ping(host: str, count: int = 3) -> dict:
    host = _validate_host(host)
    count = _bounded_int(count, 3, 1, 10, "die Anzahl der Pakete")
    code, output = await _run(["ping", "-c", str(count), "-W", "2", "-n", host], timeout=count * 3 + 5)
    match = re.search(r"(\d+)% packet loss", output)
    loss = int(match.group(1)) if match else (0 if code == 0 else 100)
    rtt = re.search(r"= [\d.]+/([\d.]+)/", output)
    average_ms = float(rtt.group(1)) if rtt else None

    if code == 127:
        explanation = output
    elif loss == 0:
        explanation = f"{host} ist erreichbar und antwortet zuverlässig" + (
            f" (durchschnittlich {average_ms:.0f} Millisekunden)." if average_ms else "."
        )
    elif loss < 100:
        explanation = (f"{host} antwortet, aber {loss} % der Anfragen gehen verloren. "
                       "Das deutet auf eine instabile Verbindung hin -- bei WLAN oft schlechter Empfang.")
    else:
        explanation = (f"{host} antwortet gar nicht. Das Gerät ist entweder aus, nicht im Netzwerk, "
                       "oder es blockiert solche Anfragen absichtlich (manche tun das).")
    return {"host": host, "reachable": loss < 100, "packetLossPercent": loss,
            "averageMs": average_ms, "explanation": explanation, "raw": output[:2000]}


async def dns_lookup(name: str) -> dict:
    name = _validate_host(name)
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(name, None, proto=socket.IPPROTO_TCP), timeout=6.0
        )
    except (socket.gaierror, asyncio.TimeoutError, OSError) as exc:
        return {"name": name, "resolved": False, "addresses": [],
                "explanation": (f"Der Name '{name}' lässt sich nicht in eine IP-Adresse übersetzen ({exc}). "
                                "Wenn das auch für bekannte Adressen wie google.de gilt, ist die "
                                "Namensauflösung (DNS) im Netzwerk gestört -- meist am Router.")}
    addresses = sorted({info[4][0] for info in infos})
    return {"name": name, "resolved": True, "addresses": addresses,
            "explanation": f"'{name}' wird aufgelöst zu {', '.join(addresses)}. Die Namensauflösung funktioniert."}


async def reverse_dns(ip: str) -> dict:
    ip = _validate_host(ip)
    loop = asyncio.get_running_loop()
    try:
        host, _, _ = await asyncio.wait_for(loop.run_in_executor(None, socket.gethostbyaddr, ip), timeout=5.0)
    except (OSError, asyncio.TimeoutError):
        return {"ip": ip, "hostname": "", "explanation": f"Zu {ip} ist kein Gerätename hinterlegt."}
    return {"ip": ip, "hostname": host, "explanation": f"{ip} gehört zum Gerät mit dem Namen '{host}'."}


async def check_port(host: str, port: int, timeout_s: float = 3.0) -> dict:
    host = _validate_host(host)
    port = _validate_port(port)
    await _ensure_allowed_target(host)
    from . import ports as port_catalog
    service, meaning = port_catalog.label_for(port)
    started = time.monotonic()
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout_s)
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        elapsed = (time.monotonic() - started) * 1000
        return {"host": host, "port": port, "open": True, "service": service, "elapsedMs": round(elapsed),
                "explanation": f"Port {port} ({service} -- {meaning}) auf {host} ist offen und nimmt Verbindungen an."}
    except asyncio.TimeoutError:
        return {"host": host, "port": port, "open": False, "service": service,
                "explanation": (f"Port {port} ({service}) auf {host} antwortet nicht. Entweder läuft der Dienst "
                                "nicht, oder eine Firewall blockiert ihn stillschweigend.")}
    except OSError as exc:
        return {"host": host, "port": port, "open": False, "service": service,
                "explanation": (f"Port {port} ({service}) auf {host} ist geschlossen -- die Verbindung wurde aktiv "
                                f"abgelehnt ({exc.strerror or exc}). Der Dienst läuft dort also nicht.")}


_HTTP_MAX_REDIRECTS = 5
_HTTP_MAX_BYTES = 256 * 1024
_HTTP_TOTAL_TIMEOUT = 15.0


def _url_host(url: str) -> str:
    try:
        parsed = httpx.URL(url)
        host = parsed.host
    except (httpx.InvalidURL, ValueError) as exc:
        raise DiagnosticError(f"'{url}' ist keine gültige Adresse.") from exc
    if not host:
        raise DiagnosticError(f"'{url}' enthält keinen Gerätenamen und keine IP-Adresse.")
    _ensure_encodable(host)
    if parsed.port is not None:
        _validate_port(parsed.port)
    return host


async def _fetch_page(url: str) -> tuple[httpx.Response, bytes]:
    """GET with redirects followed by hand, so every hop's target is checked, and with the body
    capped at _HTTP_MAX_BYTES -- only the status, a header and the <title> are needed."""
    # verify=False: home devices almost universally use self-signed certificates, and a
    # certificate error would mask the actual question ("antwortet die Oberfläche?").
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0), verify=False,
                                 follow_redirects=False) as client:
        for _ in range(_HTTP_MAX_REDIRECTS + 1):
            await _ensure_allowed_target(_url_host(url))
            async with client.stream("GET", url) as resp:
                if resp.is_redirect and resp.headers.get("location"):
                    url = str(resp.url.join(resp.headers["location"]))
                    if not url.startswith(("http://", "https://")):
                        raise DiagnosticError("Die Seite leitet auf eine Adresse um, die kein http(s) ist.")
                    continue
                body = b""
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) >= _HTTP_MAX_BYTES:
                        break
                return resp, body[:_HTTP_MAX_BYTES]
    raise DiagnosticError(f"Die Seite leitet mehr als {_HTTP_MAX_REDIRECTS}-mal weiter.")


async def http_check(url: str) -> dict:
    url = _text(url)
    if not url.startswith(("http://", "https://")):
        raise DiagnosticError("Bitte eine vollständige Adresse angeben, die mit http:// oder https:// beginnt.")
    _url_host(url)
    started = time.monotonic()
    try:
        resp, body = await asyncio.wait_for(_fetch_page(url), timeout=_HTTP_TOTAL_TIMEOUT)
    except asyncio.TimeoutError:
        return {"url": url, "reachable": False,
                "explanation": f"Die Seite {url} hat nicht innerhalb von {_HTTP_TOTAL_TIMEOUT:.0f} Sekunden geantwortet."}
    except UnicodeError as exc:  # httpx builds the redirect target itself; `url` was checked above
        raise DiagnosticError("Die Seite leitet auf eine ungültige Adresse um.") from exc
    except httpx.HTTPError as exc:
        return {"url": url, "reachable": False,
                "explanation": f"Die Seite {url} ist nicht erreichbar ({exc.__class__.__name__}: {exc})."}
    elapsed = (time.monotonic() - started) * 1000
    try:
        text = body.decode(resp.encoding or "utf-8", "replace")
    except (LookupError, UnicodeError):  # a codec Python knows but cannot use here, e.g. "base64", "idna"
        text = body.decode("utf-8", "replace")
    title_match = re.search(r"<title[^>]*>(.*?)</title>", text[:20000], re.IGNORECASE | re.DOTALL)
    title = re.sub(r"\s+", " ", title_match.group(1)).strip()[:120] if title_match else ""
    return {"url": url, "reachable": True, "status": resp.status_code, "title": title,
            "server": resp.headers.get("server", ""), "elapsedMs": round(elapsed),
            "explanation": (f"{url} antwortet mit Statuscode {resp.status_code}"
                            + (f' und dem Seitentitel "{title}"' if title else "")
                            + f" in {elapsed:.0f} Millisekunden.")}


async def traceroute(host: str, max_hops: int = 15) -> dict:
    host = _validate_host(host)
    max_hops = _bounded_int(max_hops, 15, 1, 30, "die maximale Zahl der Zwischenstationen")
    global _traceroute_slots
    if _traceroute_slots >= _MAX_TRACEROUTES:
        raise DiagnosticBusy("Es laufen bereits mehrere Traceroutes. Bitte kurz warten und noch einmal versuchen.")
    _traceroute_slots += 1
    try:
        code, output = await _run(
            ["traceroute", "-n", "-w", "1", "-q", "1", "-m", str(max_hops), host], timeout=max_hops * 2 + 10
        )
    finally:
        _traceroute_slots -= 1
    if code == 127:
        return {"host": host, "hops": [], "explanation": output}
    hops = []
    for line in output.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit():
            hops.append({"hop": int(parts[0]), "address": parts[1]})
    return {"host": host, "hops": hops, "raw": output[:3000],
            "explanation": (f"Der Weg zu {host} führt über {len(hops)} Zwischenstationen. Die erste ist "
                            "normalerweise der eigene Router; bricht die Kette gleich danach ab, liegt das "
                            "Problem beim Internetanbieter, nicht im Heimnetz."
                            if hops else f"Zu {host} ließ sich kein Weg ermitteln.")}


async def dns_check(names: list[str] | None = None) -> dict:
    """Tests name resolution end to end and says where it breaks.

    Uses external names on purpose: resolving only local hostnames succeeds even when the router's
    forwarder to the internet is dead, which is the failure people actually hit. Timing is
    reported because a resolver that answers after four seconds is broken in practice even though
    every single lookup technically succeeds.
    """
    from . import discovery

    if names is not None and not isinstance(names, list):
        raise DiagnosticError("Die zu prüfenden Namen müssen als Liste angegeben werden.")
    names = [n.strip() for n in (names or ["www.google.com", "heise.de", "github.com"])
             if isinstance(n, str) and n.strip()]
    servers = discovery.dns_servers()

    results = []
    for name in names[:8]:
        started = time.monotonic()
        outcome = await dns_lookup(name)
        outcome["elapsedMs"] = round((time.monotonic() - started) * 1000)
        results.append(outcome)

    resolved = [r for r in results if r["resolved"]]
    slow = [r for r in resolved if r["elapsedMs"] > 1500]

    if not results:
        verdict = "Es wurden keine Namen zum Prüfen angegeben."
    elif not resolved:
        verdict = ("Kein einziger Name ließ sich auflösen. Die Namensauflösung im Netz ist gestört — "
                   "meist liegt das am Router oder an einem Filter wie Pi-hole, der nicht mehr antwortet. "
                   "Internetseiten sind dann nicht erreichbar, obwohl die Verbindung selbst steht.")
    elif len(resolved) < len(results):
        failed = ", ".join(r["name"] for r in results if not r["resolved"])
        verdict = (f"Die Namensauflösung funktioniert grundsätzlich, aber nicht für: {failed}. "
                   "Das deutet eher auf einen Filter oder eine Sperre für einzelne Adressen hin als "
                   "auf einen allgemeinen Ausfall.")
    elif slow:
        verdict = (f"Alle Namen ließen sich auflösen, aber {len(slow)} davon auffällig langsam "
                   f"(über 1,5 Sekunden). Das bremst jeden Seitenaufruf spürbar aus.")
    else:
        verdict = "Die Namensauflösung funktioniert einwandfrei."

    return {
        "servers": servers,
        "results": results,
        "resolvedCount": len(resolved),
        "totalCount": len(results),
        "explanation": verdict,
        "serversExplanation": (
            f"Angefragt werden die Server: {', '.join(servers)}."
            if servers else
            "Es ist kein DNS-Server eingetragen — das ist bereits die Ursache."
        ),
    }


async def internet_check() -> dict:
    """The check a layperson actually wants: is it the internet, the router, or just one service?
    Split into three independent layers so the answer says *where* it breaks."""
    dns_task = dns_lookup("www.google.com")
    ping_task = ping("1.1.1.1", count=2)
    dns_result, ping_result = await asyncio.gather(dns_task, ping_task, return_exceptions=True)
    dns_ok = isinstance(dns_result, dict) and dns_result.get("resolved")
    ping_ok = isinstance(ping_result, dict) and ping_result.get("reachable")

    http_ok = False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
            resp = await client.get("https://www.gstatic.com/generate_204")
        http_ok = resp.status_code in (200, 204)
    except httpx.HTTPError:
        http_ok = False

    if dns_ok and ping_ok and http_ok:
        verdict = "Die Internetverbindung funktioniert vollständig."
    elif ping_ok and not dns_ok:
        verdict = ("Das Internet ist grundsätzlich erreichbar, aber die Namensauflösung (DNS) ist gestört: "
                   "Adressen wie google.de lassen sich nicht in IP-Adressen übersetzen. Das ist fast immer "
                   "eine Einstellung am Router.")
    elif ping_ok and dns_ok and not http_ok:
        verdict = ("Internet und Namensauflösung funktionieren, aber Webseiten werden blockiert. Ein Filter, "
                   "eine Kindersicherung oder ein Proxy könnte dazwischenfunken.")
    elif not ping_ok:
        verdict = ("Es besteht keine Verbindung ins Internet. Als Nächstes prüfen: Leuchtet am Router die "
                   "Internet-/DSL-Lampe? Wenn nicht, liegt es an der Leitung oder am Anbieter, nicht am Heimnetz.")
    else:
        verdict = "Die Internetverbindung ist nur teilweise nutzbar."

    return {"dnsWorks": dns_ok, "internetReachable": ping_ok, "websitesLoad": http_ok,
            "explanation": verdict,
            "details": {"dns": dns_result if isinstance(dns_result, dict) else str(dns_result),
                        "ping": ping_result if isinstance(ping_result, dict) else str(ping_result)}}


# Cloudflare's own public speed-test backend (the same one speed.cloudflare.com's page in a
# browser talks to) -- free, no account/API key, and already the kind of well-known internet
# infrastructure this module leans on elsewhere (1.1.1.1 for ping, gstatic for the captive-portal
# check above), so this needs neither a new dependency nor picking some third party's server as a
# default. Undocumented as a formal API, but stable and widely relied on by other open-source
# speed-test tools for exactly this reason.
_SPEEDTEST_DOWNLOAD_URL = "https://speed.cloudflare.com/__down"
_SPEEDTEST_UPLOAD_URL = "https://speed.cloudflare.com/__up"
_SPEEDTEST_DOWNLOAD_BYTES = 25_000_000  # 25 MB -- past TCP slow-start, so the number means something
_SPEEDTEST_UPLOAD_BYTES = 10_000_000  # 10 MB -- uploads are usually the slower direction at home
_SPEEDTEST_LATENCY_SAMPLES = 5  # 0-byte requests on the already-open connection; the median is reported


async def speedtest() -> dict:
    """Measures actual internet throughput against Cloudflare's public speed-test endpoint.

    Deliberately NOT wired into tools.py: every other check in this module is near-instant and a
    few bytes, "bounded" the way the module docstring promises, so the chat assistant can run any
    of them freely. A real speed test moves tens of megabytes and takes several seconds by design
    -- the opposite of bounded -- so it only ever runs from an explicit button click, never
    something an LLM decides to trigger on its own (possibly repeatedly) mid-conversation.

    Latency is measured as its own near-zero-byte requests rather than derived from the download
    timing, since a multi-second bulk transfer's start-to-finish time says nothing useful about
    round-trip time. The first request only opens the connection (TCP + TLS) and is discarded; the
    reported value is the median of ``_SPEEDTEST_LATENCY_SAMPLES`` further requests that reuse it
    via keep-alive, each timed until the full body has arrived.
    """
    if _speedtest_lock.locked():
        raise DiagnosticBusy("Es läuft bereits ein Speedtest. Bitte kurz warten.")
    async with _speedtest_lock:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=8.0)) as client:
                await client.get(f"{_SPEEDTEST_DOWNLOAD_URL}?bytes=0")  # warm-up: connection setup, discarded
                samples = []
                for _ in range(_SPEEDTEST_LATENCY_SAMPLES):
                    ping_started = time.monotonic()
                    await client.get(f"{_SPEEDTEST_DOWNLOAD_URL}?bytes=0")
                    samples.append((time.monotonic() - ping_started) * 1000)
                ping_ms = round(statistics.median(samples))

                download_started = time.monotonic()
                response = await client.get(f"{_SPEEDTEST_DOWNLOAD_URL}?bytes={_SPEEDTEST_DOWNLOAD_BYTES}")
                downloaded = len(response.content)
                download_elapsed = time.monotonic() - download_started
                download_mbps = (downloaded * 8 / 1_000_000) / download_elapsed if download_elapsed > 0 else 0.0

                payload = os.urandom(_SPEEDTEST_UPLOAD_BYTES)
                upload_started = time.monotonic()
                await client.post(_SPEEDTEST_UPLOAD_URL, content=payload)
                upload_elapsed = time.monotonic() - upload_started
                upload_mbps = (len(payload) * 8 / 1_000_000) / upload_elapsed if upload_elapsed > 0 else 0.0
        except httpx.HTTPError as exc:
            return {"ok": False, "error": f"Speedtest fehlgeschlagen -- ist eine Internetverbindung vorhanden? ({exc})",
                    "downloadMbps": None, "uploadMbps": None, "pingMs": None, "explanation": ""}

    return {
        "ok": True, "error": "",
        "downloadMbps": round(download_mbps, 1),
        "uploadMbps": round(upload_mbps, 1),
        "pingMs": ping_ms,
        "explanation": (
            f"Download {download_mbps:.0f} Mbit/s, Upload {upload_mbps:.0f} Mbit/s, "
            f"Latenz {ping_ms:.0f} ms (gemessen gegen speed.cloudflare.com)."
        ),
    }
