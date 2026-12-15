"""Check that Samsung's firmware servers answer the way BitFire expects (runs in CI).

Prints GitHub annotations so the results show up on the run page.
"""
import sys
import traceback

sys.path.insert(0, ".")

import requests  # noqa: E402

from bitfire.samsung import fus, versions  # noqa: E402

MODELS = [("SM-S928B", "EUX"), ("SM-S918B", "EUX"), ("SM-A556E", "INS"), ("SM-S928U1", "XAA"), ("SM-S928B/DS", "EUX")]


def note(msg):
    print(f"::notice title=server-check::{msg}")


for model, csc in MODELS:
    url = versions.VERSION_XML_URL.format(csc=csc, model=versions.normalize_model(model))
    try:
        r = requests.get(url, headers={"User-Agent": versions.USER_AGENT}, timeout=20)
        latest = ""
        if r.ok:
            lv, android, hist = versions.parse_version_xml(r.text)
            latest = f"latest={lv} android={android} history={len(hist)}"
        note(f"version.xml {model}/{csc} -> HTTP {r.status_code} {latest} [{url}]")
    except Exception as e:
        note(f"version.xml {model}/{csc} -> {type(e).__name__}: {e}")

for path in ("NF_DownloadGenerateNonce.do",):
    try:
        r = requests.post(fus.FUS_URL + path, headers={"Authorization": 'FUS nonce="", signature="", nc="", type="", realm="", newauth="1"',
                                                       "User-Agent": fus.USER_AGENT, "X-FUS-Protocol-Ver": "2.0"}, timeout=20)
        note(f"FUS {path} -> HTTP {r.status_code} nonce_header={'NONCE' in r.headers} headers={sorted(r.headers)[:12]} body={r.text[:150]!r}")
    except Exception as e:
        note(f"FUS {path} -> {type(e).__name__}: {e}")

try:
    c = fus.FUSClient()
    note(f"FUSClient nonce OK (len {len(c.nonce)})")
    # An inform with an obviously invalid id still shows whether the endpoint exists (expect a FUS status, not HTTP 404).
    lv, _, _ = versions.parse_version_xml(versions.fetch_version_xml("SM-S928B", "EUX"))
    text = c._request("NF_DownloadBinaryInform.do", fus.build_binary_inform(str(lv), "SM-S928B", "EUX", "000000000000000", c.nonce))
    note(f"BinaryInform endpoint answered: {text[:300]!r}")
except Exception as e:
    note(f"FUS client -> {type(e).__name__}: {e} | {traceback.format_exc()[-300:]!r}")

for host in ("http://cloud-neofussvr.samsungmobile.com/NF_DownloadBinaryForMass.do?file=x",
             "https://cloud-neofussvr.samsungmobile.com/NF_DownloadBinaryForMass.do?file=x"):
    try:
        r = requests.get(host, headers={"User-Agent": fus.USER_AGENT}, timeout=20, stream=True)
        note(f"download host {host.split('/')[2]} ({host.split(':')[0]}) -> HTTP {r.status_code}")
    except Exception as e:
        note(f"download host {host} -> {type(e).__name__}: {e}")
