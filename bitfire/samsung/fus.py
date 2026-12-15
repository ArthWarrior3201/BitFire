"""Samsung Firmware Update Server (FUS) client.

This is the same server Samsung Smart Switch talks to. Every firmware file comes straight
from Samsung (``neofussvr`` / ``cloud-neofussvr.samsungmobile.com``), encrypted, and is
decrypted locally with a key derived from the server's response.

FUS identifies the phone by model + CSC + IMEI (or serial number). Samsung does **not**
reveal a phone's IMEI from its model number. BitFire reads the IMEI from the phone over
USB, or the user types it in (dial *#06#).
"""

from __future__ import annotations

import base64
import hashlib
import os
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Callable

import requests
from Cryptodome.Cipher import AES

from .versions import FirmwareVersion, normalize_model

FUS_URL = "https://neofussvr.sslcs.cdngc.net/"
CLOUD_URL = "http://cloud-neofussvr.samsungmobile.com/NF_DownloadBinaryForMass.do"
USER_AGENT = "Kies2.0_FUS"

# Fixed key material used by Samsung's FUS clients.
_KEY_1 = "jqw2zntssasudk3zuwwx4tnqz5h3b6i4"
_KEY_2 = "ifzg4ovyl3cyl3a5"

# Some multi-country CSCs need the country fields filled in.
_REGION_EXTRAS = {
    "EUX": {"DEVICE_AID_CODE": "EUX", "DEVICE_CC_CODE": "DE", "MCC_NUM": "262", "MNC_NUM": "01"},
    "EUY": {"DEVICE_AID_CODE": "EUY", "DEVICE_CC_CODE": "RS", "MCC_NUM": "220", "MNC_NUM": "01"},
}

ProgressFn = Callable[[int, int], None]


class FUSError(RuntimeError):
    pass


class Cancelled(RuntimeError):
    pass


# --------------------------------------------------------------------------- crypto

def _pad(d: bytes) -> bytes:
    n = 16 - (len(d) % 16)
    return d + bytes([n]) * n


def _unpad(d: bytes) -> bytes:
    if not d or d[-1] < 1 or d[-1] > 16:
        raise FUSError("The downloaded firmware didn't decrypt correctly - it may be incomplete. Delete it and download again.")
    return d[: -d[-1]]


def aes_cbc_encrypt(data: bytes, key: bytes) -> bytes:
    return AES.new(key, AES.MODE_CBC, key[:16]).encrypt(_pad(data))


def aes_cbc_decrypt(data: bytes, key: bytes) -> bytes:
    return _unpad(AES.new(key, AES.MODE_CBC, key[:16]).decrypt(data))


def decrypt_nonce(encoded: str) -> str:
    return aes_cbc_decrypt(base64.b64decode(encoded), _KEY_1.encode()).decode()


def nonce_key(nonce: str) -> bytes:
    return ("".join(_KEY_1[ord(nonce[i]) % 16] for i in range(16)) + _KEY_2).encode()


def auth_signature(nonce: str) -> str:
    return base64.b64encode(aes_cbc_encrypt(nonce.encode(), nonce_key(nonce))).decode()


def logic_check(inp: str, nonce: str) -> str:
    if len(inp) < 16:
        raise FUSError("That firmware version looks incomplete. Press Check again to refresh the list.")
    return "".join(inp[ord(c) & 0xF] for c in nonce)


def enc4_key(latest_fw_version: str, logic_value: str) -> bytes:
    return hashlib.md5(logic_check(latest_fw_version, logic_value).encode()).digest()


def enc2_key(version: str, model: str, csc: str) -> bytes:
    return hashlib.md5(f"{csc}:{model}:{version}".encode()).digest()


def luhn_ok(digits: str) -> bool:
    if not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def validate_device_id(value: str) -> str:
    """Accept a real 15-digit IMEI (Luhn-checked) or a Samsung serial number."""
    v = value.strip().replace(" ", "").replace("-", "").upper()
    if v.isdigit():
        if len(v) != 15 or not luhn_ok(v):
            raise FUSError("That IMEI is not valid. Dial *#06# on the phone and copy the 15-digit IMEI exactly.")
        return v
    if 8 <= len(v) <= 14 and v.isalnum():
        return v  # serial number (Wi-Fi only models have no IMEI)
    raise FUSError("Enter the phone's 15-digit IMEI (dial *#06#) or its serial number.")


def _xml_msg(params: dict) -> bytes:
    msg = ET.Element("FUSMsg")
    ET.SubElement(ET.SubElement(msg, "FUSHdr"), "ProtoVer").text = "1.0"
    put = ET.SubElement(ET.SubElement(msg, "FUSBody"), "Put")
    for k, v in params.items():
        ET.SubElement(ET.SubElement(put, k), "Data").text = str(v)
    return ET.tostring(msg)


def build_binary_inform(fw: str, model: str, csc: str, device_id: str, nonce: str) -> bytes:
    params = {
        "ACCESS_MODE": 2,
        "BINARY_NATURE": 1,
        "CLIENT_PRODUCT": "Smart Switch",
        "CLIENT_VERSION": "4.3.23123_1",
        "DEVICE_FW_VERSION": fw,
        "DEVICE_LOCAL_CODE": csc,
        "DEVICE_MODEL_NAME": model,
        "DEVICE_PLATFORM": "Android",
        "UPGRADE_VARIABLE": "0",
        "OBEX_SUPPORT": "0",
        "LOGIC_CHECK": logic_check(fw, nonce),
        # FUS takes either the IMEI or, for Wi-Fi-only models, the serial number here.
        "DEVICE_IMEI_PUSH": device_id,
    }
    params.update(_REGION_EXTRAS.get(csc, {}))
    return _xml_msg(params)


def build_binary_init(filename: str, nonce: str) -> bytes:
    check = filename.split(".")[0][-16:]
    return _xml_msg({"BINARY_FILE_NAME": filename, "LOGIC_CHECK": logic_check(check, nonce)})


# --------------------------------------------------------------------------- client

@dataclass
class BinaryInfo:
    model: str
    csc: str
    version: str           # the version FUS will serve
    filename: str          # e.g. SM-S928B_2_20241101....zip.enc4
    model_path: str
    size: int
    logic_value: str | None
    description: str = ""

    @property
    def decryption_key(self) -> bytes:
        if self.filename.endswith(".enc4"):
            if not self.logic_value:
                raise FUSError("Samsung didn't send the key needed to unlock this firmware. Press Download again.")
            return enc4_key(self.version, self.logic_value)
        if self.filename.endswith(".enc2"):
            return enc2_key(self.version, self.model, self.csc)
        raise FUSError("Samsung sent this firmware in a format BitFire doesn't recognise. Please report it on GitHub.")


def _find(root: ET.Element, path: str) -> str | None:
    el = root.find(path)
    return el.text if el is not None else None


class FUSClient:
    def __init__(self, session: requests.Session | None = None, timeout: float = 30):
        self.http = session or requests.Session()
        self.timeout = timeout
        self.auth = ""
        self.enc_nonce = ""
        self.nonce = ""
        self._request("NF_DownloadGenerateNonce.do")

    def _request(self, path: str, data: bytes = b"") -> str:
        authv = f'FUS nonce="", signature="{self.auth}", nc="", type="", realm="", newauth="1"'
        r = self.http.post(FUS_URL + path, data=data, timeout=self.timeout,
                           headers={"Authorization": authv, "User-Agent": USER_AGENT,
                                    "X-FUS-Protocol-Ver": "2.0"})
        if "NONCE" in r.headers:
            self.enc_nonce = r.headers["NONCE"]
            self.nonce = decrypt_nonce(self.enc_nonce)
            self.auth = auth_signature(self.nonce)
        r.raise_for_status()
        return r.text

    def binary_inform(self, version: FirmwareVersion | str, model: str, csc: str, device_id: str) -> BinaryInfo:
        model = normalize_model(model)
        csc = csc.strip().upper()
        fw = str(version if isinstance(version, FirmwareVersion) else FirmwareVersion.parse(version))
        device_id = validate_device_id(device_id)
        text = self._request("NF_DownloadBinaryInform.do",
                             build_binary_inform(fw, model, csc, device_id, self.nonce))
        root = ET.fromstring(text)
        status = _find(root, "./FUSBody/Results/Status")
        if status != "200":
            raise FUSError(self._status_message(status, fw))
        filename = _find(root, "./FUSBody/Put/BINARY_NAME/Data")
        size = _find(root, "./FUSBody/Put/BINARY_BYTE_SIZE/Data")
        path = _find(root, "./FUSBody/Put/MODEL_PATH/Data")
        if not filename or not size or path is None:
            raise FUSError("Samsung's server sent an incomplete answer. Please try again in a moment.")
        return BinaryInfo(
            model=model, csc=csc,
            version=_find(root, "./FUSBody/Results/LATEST_FW_VERSION/Data") or fw,
            filename=filename, model_path=path, size=int(size),
            logic_value=_find(root, "./FUSBody/Put/LOGIC_VALUE_FACTORY/Data"),
            description=_find(root, "./FUSBody/Put/DESCRIPTION/Data") or "",
        )

    @staticmethod
    def _status_message(status: str | None, fw: str) -> str:
        if status == "408":
            return f"Samsung no longer serves {fw.split('/')[0]} for this model/region (only the newest build is kept)."
        if status in ("400", "401"):
            return "Samsung rejected the request. Check the model, CSC region and IMEI belong to the same phone."
        return "Samsung's server couldn't provide this firmware right now. Please try again in a few minutes."

    def download(self, info: BinaryInfo, dest: str, progress: ProgressFn | None = None,
                 cancel: threading.Event | None = None) -> str:
        """Download the encrypted firmware to ``dest`` (resumes a partial file)."""
        self._request("NF_DownloadBinaryInitForMass.do", build_binary_init(info.filename, self.nonce))
        start = os.path.getsize(dest) if os.path.exists(dest) else 0
        if start > info.size:
            os.remove(dest)
            start = 0
        if start == info.size:
            if progress:
                progress(start, info.size)
            return dest
        # The file path must be sent exactly as Samsung gave it: "?file=/neofus/9/NAME.zip.enc4".
        # URL-encoding the slashes (%2F) makes the download server answer 404.
        url = f"{CLOUD_URL}?file={info.model_path}{info.filename}"
        r = None
        for attempt in range(2):
            authv = (f'FUS nonce="{self.enc_nonce}", signature="{self.auth}", nc="", type="", '
                     f'realm="", newauth="1"')
            headers = {"Authorization": authv, "User-Agent": USER_AGENT, "X-FUS-Protocol-Ver": "2.0"}
            if start:
                headers["Range"] = f"bytes={start}-"
            r = self.http.get(url, headers=headers, stream=True, timeout=self.timeout)
            if r.status_code not in (401, 403, 404) or attempt:
                break
            # Session expired between steps: sign in again and retry once.
            r.close()
            self._request("NF_DownloadGenerateNonce.do")
            self._request("NF_DownloadBinaryInitForMass.do", build_binary_init(info.filename, self.nonce))
        if r.status_code == 416:
            start = 0  # partial file no longer valid on the server; start over
            r = self.http.get(url, headers={k: v for k, v in headers.items() if k != "Range"},
                              stream=True, timeout=self.timeout)
        if r.status_code in (401, 403, 404):
            raise FUSError("Samsung's download server didn't hand out this file. Samsung may have just replaced "
                           "this build with a newer one - press Check again, then Download.")
        r.raise_for_status()
        if start and r.status_code != 206:
            start = 0  # server ignored the range: start over
        expected_md5 = r.headers.get("Content-MD5")
        done = start
        with open(dest, "ab" if start else "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                if cancel is not None and cancel.is_set():
                    raise Cancelled("Download paused - press Download again to resume")
                if chunk:
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, info.size)
        if done != info.size:
            raise FUSError("The download was interrupted. Press Download again to continue where it stopped.")
        if expected_md5:
            want = base64.b64decode(expected_md5).hex()
            if file_md5(dest) != want:
                os.remove(dest)
                raise FUSError("The downloaded file is corrupt (MD5 mismatch) and was deleted. Please download again.")
        return dest


def file_md5(path: str, progress: ProgressFn | None = None) -> str:
    h = hashlib.md5()
    total = os.path.getsize(path)
    done = 0
    with open(path, "rb") as f:
        while chunk := f.read(4 << 20):
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()


def decrypt_file(src: str, dst: str, key: bytes, progress: ProgressFn | None = None,
                 cancel: threading.Event | None = None) -> str:
    total = os.path.getsize(src)
    if total % 16:
        raise FUSError("The download is incomplete. Press Download again to finish it.")
    cipher = AES.new(key, AES.MODE_ECB)
    done = 0
    chunk_size = 4 << 20
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while True:
            block = fin.read(chunk_size)
            if not block:
                break
            if cancel is not None and cancel.is_set():
                raise Cancelled("Decryption cancelled")
            done += len(block)
            plain = cipher.decrypt(block)
            if done == total:
                plain = _unpad(plain)
            fout.write(plain)
            if progress:
                progress(done, total)
    return dst


def fetch_firmware(client: FUSClient, info: BinaryInfo, out_dir: str,
                   progress: Callable[[int, int, str], None] | None = None,
                   cancel: threading.Event | None = None) -> str:
    """Download the official .enc4 from Samsung, decrypt it into a ready-to-flash .zip,
    then delete the .enc4. Returns the .zip path. Re-running resumes a partial download."""
    os.makedirs(out_dir, exist_ok=True)
    enc = os.path.join(out_dir, info.filename)
    zip_path = enc.rsplit(".", 1)[0] if enc.endswith((".enc4", ".enc2")) else enc + ".zip"
    if os.path.exists(zip_path) and not os.path.exists(enc):
        return zip_path  # already done earlier
    client.download(info, enc, (lambda d, t: progress(d, t, "Downloading")) if progress else None, cancel)
    tmp = zip_path + ".part"
    decrypt_file(enc, tmp, info.decryption_key,
                 (lambda d, t: progress(d, t, "Decrypting")) if progress else None, cancel)
    os.replace(tmp, zip_path)
    os.remove(enc)
    return zip_path
