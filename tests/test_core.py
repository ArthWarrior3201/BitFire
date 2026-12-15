import base64
import hashlib
import io
import os
import struct
import tarfile

import lz4.frame
import pytest

from bitfire.samsung import fus, odin, package, pit, versions
from bitfire.samsung.device import parse_devconinfo

VERSION_XML = """<?xml version="1.0" encoding="UTF-8"?>
<versioninfo><firmware><model>SM-S928B</model><cc>EUX</cc><version>
<latest o="15">S928BXXU4BYC1/S928BOXM4BYC1/S928BXXU4BYC1/S928BXXU4BYC1</latest>
<upgrade>
<value rcount="1" fwsize="1">S928BXXS3AXL2/S928BOXM3AXL2/S928BXXS3AXL2/S928BXXS3AXL2</value>
<value rcount="1" fwsize="1">S928BXXU3AXK1/S928BOXM3AXK1/S928BXXU3AXK1/S928BXXU3AXK1</value>
<value rcount="1" fwsize="1">S928BXXU1AXB5/S928BOXM1AXB5/S928BXXU1AXB5/</value>
<value rcount="1" fwsize="1">S928BXXU1AWLM/S928BOXM1AWLM/S928BXXU1AWLM/S928BXXU1AWLM</value>
</upgrade></version></firmware></versioninfo>"""


# ---------------------------------------------------------------- versions

def test_normalize_model():
    assert versions.normalize_model("sm s928b") == "SM-S928B"
    assert versions.normalize_model("s928b") == "SM-S928B"
    assert versions.normalize_model("SMS928B") == "SM-S928B"
    assert versions.normalize_model(" SM-S928B ") == "SM-S928B"


def test_build_parse():
    b = versions.BuildVersion.parse("S928BXXU3AXK1")
    assert (b.bootloader, b.year, b.month, b.build, b.update_type) == (3, 2024, 11, 1, "U")


def test_only_upgrades_never_downgrades():
    ups = versions.list_upgrades("S928BXXU3AXK1", VERSION_XML)
    pdas = [u.version.pda for u in ups]
    assert pdas == ["S928BXXU4BYC1", "S928BXXS3AXL2"]
    assert ups[0].is_latest and ups[0].android == "15"
    assert "One UI 7" in ups[0].os_label


def test_lower_bootloader_is_never_offered():
    newer_date_lower_bit = """<versioninfo><firmware><version>
    <latest o="14">S928BXXU2AYA1/S928BOXM2AYA1/S928BXXU2AYA1/S928BXXU2AYA1</latest>
    </version></firmware></versioninfo>"""
    assert versions.list_upgrades("S928BXXU3AXK1", newer_date_lower_bit) == []


def test_up_to_date():
    assert versions.list_upgrades("S928BXXU4BYC1", VERSION_XML) == []


def test_normalize_three_part():
    v = versions.FirmwareVersion.parse("S928BXXU1AXB5/S928BOXM1AXB5/")
    assert str(v) == "S928BXXU1AXB5/S928BOXM1AXB5/S928BXXU1AXB5/S928BXXU1AXB5"


# ---------------------------------------------------------------- FUS crypto

def test_nonce_roundtrip_and_auth():
    nonce = "AbCdEfGhIjKlMnOp"
    enc = base64.b64encode(fus.aes_cbc_encrypt(nonce.encode(), fus._KEY_1.encode())).decode()
    assert fus.decrypt_nonce(enc) == nonce
    sig = base64.b64decode(fus.auth_signature(nonce))
    assert fus.aes_cbc_decrypt(sig, fus.nonce_key(nonce)) == nonce.encode()


def test_logic_check():
    assert fus.logic_check("0123456789abcdef", "\x00\x01\x0f\x10") == "01f0"
    with pytest.raises(fus.FUSError):
        fus.logic_check("short", "x")


def test_inform_xml_contains_fields():
    xml = fus.build_binary_inform("A" * 16, "SM-S928B", "EUX", "356789012345672", "N" * 16).decode()
    for f in ("DEVICE_IMEI_PUSH", "356789012345672", "DEVICE_MODEL_NAME", "LOGIC_CHECK", "DEVICE_AID_CODE"):
        assert f in xml


def test_imei_validation():
    assert fus.validate_device_id("35 678901 234567 2") == "356789012345672"
    with pytest.raises(fus.FUSError):
        fus.validate_device_id("356789012345675")  # bad Luhn
    assert fus.validate_device_id("R5CW1234ABC") == "R5CW1234ABC"


def test_decrypt_file(tmp_path):
    from Cryptodome.Cipher import AES

    key = fus.enc2_key("V", "M", "C")
    plain = os.urandom(5_000_001)
    (tmp_path / "f.enc").write_bytes(AES.new(key, AES.MODE_ECB).encrypt(fus._pad(plain)))
    fus.decrypt_file(str(tmp_path / "f.enc"), str(tmp_path / "f.zip"), key)
    assert (tmp_path / "f.zip").read_bytes() == plain


# ---------------------------------------------------------------- device

def test_devconinfo():
    txt = ("\r\n+DEVCONINFO: MN(SM-S928B);BASE(SM-S928B);VER(S928BXXU3AXK1/S928BOXM3AXK1/S928BXXU3AXK1/"
           "S928BXXU3AXK1);HIDVER(x);MNC();MCC();PRD(EUX);;OMCCODE(EUX);SN(R5CW12345AB);"
           "IMEI(356789012345672);UN(ABC);PN();CON(AT,MTP);LOCK(NONE);LIMIT(FALSE);SDP(RUNTIME)\r\n\r\nOK\r\n")
    i = parse_devconinfo(txt)
    assert (i.model, i.csc, i.imei, i.serial) == ("SM-S928B", "EUX", "356789012345672", "R5CW12345AB")
    assert i.firmware.startswith("S928BXXU3AXK1/")


# ---------------------------------------------------------------- packages

def _make_tar_md5(path, files: dict[str, bytes], corrupt=False):
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode="w", format=tarfile.USTAR_FORMAT) as t:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    raw = bio.getvalue()
    md5 = hashlib.md5(raw).hexdigest()
    if corrupt:
        raw = raw[:600] + b"X" + raw[601:]
    path.write_bytes(raw + f"{md5}  {path.name[:-4]}\n".encode())
    return path


def test_md5_verify(tmp_path):
    good = _make_tar_md5(tmp_path / "AP_S928BXXU4BYC1_X.tar.md5", {"boot.img": b"a" * 3000})
    bad = _make_tar_md5(tmp_path / "BL_S928BXXU4BYC1_X.tar.md5", {"sboot.bin": b"b" * 3000}, corrupt=True)
    assert package.verify_md5(str(good))
    assert not package.verify_md5(str(bad))
    assert [m.name for m in package.tar_members(str(good))] == ["boot.img"]


def test_plan_home_csc_vs_csc(tmp_path):
    for n in ("BL_S928BXXU4BYC1_a.tar.md5", "AP_S928BXXU4BYC1_a.tar.md5", "CP_S928BXXU4BYC1_a.tar.md5",
              "CSC_OXM_S928BOXM4BYC1_a.tar.md5", "HOME_CSC_OXM_S928BOXM4BYC1_a.tar.md5"):
        (tmp_path / n).write_bytes(b"")
    pkg = package.FirmwarePackage.from_folder(str(tmp_path))
    assert pkg.ap_build == "S928BXXU4BYC1"
    keep = [c for c, _ in pkg.plan(keep_data=True)]
    wipe = [c for c, _ in pkg.plan(keep_data=False)]
    assert keep == ["BL", "AP", "CP", "HOME_CSC"]
    assert wipe == ["BL", "AP", "CP", "CSC"]


# ---------------------------------------------------------------- odin (simulated phone)

class FakeBootloader:
    """Minimal model of a Samsung bootloader speaking Odin, protocol v2."""

    def __init__(self, pit_blob: bytes):
        self.pit = pit_blob
        self.out = []
        self.partitions: dict[int, bytearray] = {}
        self.expect_data = 0
        self.part_idx = 0
        self.seq_buf = bytearray()
        self.packet = 1048576
        self.rebooted = False
        self.total = None

    def _ok(self, a=0, b=0):
        self.out.append(struct.pack("<ii", a, b))

    def write(self, data, timeout_ms=5000):
        if data == b"ODIN":
            self.out.append(b"LOKE")
            return
        if self.expect_data:
            assert len(data) == self.packet
            self.seq_buf += data
            self._ok(0, self.part_idx)
            self.part_idx += 1
            self.expect_data -= 1
            return
        kind, req = struct.unpack_from("<ii", data)
        arg = struct.unpack_from("<i", data, 8)[0]
        if kind == 0x64 and req == 0:
            self.out.append(struct.pack("<iBBh", 0x64, 0, 0, 2))
        elif kind == 0x64 and req == 2:
            self.total = struct.unpack_from("<q", data, 8)[0]
            self._ok()
        elif kind == 0x64:
            self._ok()
        elif kind == 0x65 and req == 1:
            self._ok(0x65, len(self.pit))
        elif kind == 0x65 and req == 2:
            self.out.append(self.pit[arg * 500:(arg + 1) * 500])
        elif kind == 0x65:
            self._ok()
        elif kind == 0x66 and req == 0:
            self._ok()
        elif kind == 0x66 and req == 2:
            self.expect_data = arg // self.packet
            self.part_idx = 0
            self.seq_buf = bytearray()
            self._ok()
        elif kind == 0x66 and req == 3:
            dest, real = struct.unpack_from("<ii", data, 8)
            pid = struct.unpack_from("<i", data, 24)[0] if dest == 0 else -1
            self.partitions.setdefault(pid, bytearray()).extend(self.seq_buf[:real])
            self._ok()
        elif kind == 0x67:
            if req == 1:
                self.rebooted = True
            self._ok()
        else:
            raise AssertionError(f"unexpected packet {kind:#x}/{req}")

    def read(self, size, timeout_ms=5000):
        return self.out.pop(0)

    def write_zlp(self):
        pass

    def read_zlp(self):
        pass

    def close(self):
        pass


def test_odin_flash_end_to_end(tmp_path):
    entries = [
        pit.PitEntry(0, 2, 10, 5, 1, 0, 0, 0, 0, "BOOTLOADER", "sboot.bin", ""),
        pit.PitEntry(0, 2, 20, 5, 1, 0, 0, 0, 0, "BOOT", "boot.img", ""),
        pit.PitEntry(0, 2, 30, 5, 1, 0, 0, 0, 0, "SUPER", "super.img", ""),
        pit.PitEntry(0, 2, 40, 5, 1, 0, 0, 0, 0, "CACHE", "cache.img", ""),
    ]
    blob = pit.build_pit(entries)
    assert [e.partition for e in pit.parse_pit(blob)] == ["BOOTLOADER", "BOOT", "SUPER", "CACHE"]

    sboot = os.urandom(70_000)
    boot = os.urandom(1_500_000)
    super_img = os.urandom(32 * 1048576 + 12345)  # spans two 30 MiB sequences
    bl = _make_tar_md5(tmp_path / "BL_S928BXXU4BYC1_a.tar.md5", {"sboot.bin": sboot})
    ap = _make_tar_md5(tmp_path / "AP_S928BXXU4BYC1_a.tar.md5",
                       {"boot.img.lz4": lz4.frame.compress(boot, store_size=True),
                        "super.img.lz4": lz4.frame.compress(super_img, store_size=False),
                        "meta-data/fota.zip": b"x"})
    csc = _make_tar_md5(tmp_path / "HOME_CSC_OXM_S928BOXM4BYC1_a.tar.md5",
                        {"cache.img": b"c" * 999, "SM-S928B.pit": blob})
    plan = [("BL", str(bl)), ("AP", str(ap)), ("HOME_CSC", str(csc))]
    odin.verify_packages(plan, lambda s: None)

    fake = FakeBootloader(blob)
    logs = []
    odin.flash(plan, fake, logs.append)
    assert fake.partitions[10] == sboot
    assert fake.partitions[20] == boot
    assert fake.partitions[30] == super_img
    assert fake.partitions[40] == b"c" * 999
    assert fake.total == len(sboot) + len(boot) + len(super_img) + 999
    assert fake.rebooted
    assert any("never re-partitions" in line for line in logs)


def test_odin_error_is_reported():
    class Failing(FakeBootloader):
        def write(self, data, timeout_ms=5000):
            if data != b"ODIN":
                self.out.append(struct.pack("<Bxxxi", 0xFF, -5))
                return
            super().write(data)

    o = odin.Odin(Failing(b""))
    o.handshake()
    with pytest.raises(odin.OdinError, match="phone error -5"):
        o.begin_session()


# ---------------------------------------------------------------- FUS client (mocked server)

class _Resp:
    def __init__(self, text="", headers=None, body=b"", status=200):
        self.text, self.headers, self.body, self.status_code = text, headers or {}, body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, chunk_size):
        for i in range(0, len(self.body), chunk_size):
            yield self.body[i:i + chunk_size]


def test_fus_client_inform_download_decrypt(tmp_path):
    from Cryptodome.Cipher import AES

    nonce = "Qwertyuiop123456"
    enc_nonce = base64.b64encode(fus.aes_cbc_encrypt(nonce.encode(), fus._KEY_1.encode())).decode()
    latest = "S928BXXU4BYC1/S928BOXM4BYC1/S928BXXU4BYC1/S928BXXU4BYC1"
    logic_value = "abcdefghijklmnop"
    key = fus.enc4_key(latest, logic_value)
    plain = os.urandom(300_000)
    encrypted = AES.new(key, AES.MODE_ECB).encrypt(fus._pad(plain))

    class Session:
        def __init__(self):
            self.calls = []

        def post(self, url, data, headers, timeout):
            self.calls.append(url)
            if url.endswith("NF_DownloadBinaryInform.do"):
                assert f'signature="{fus.auth_signature(nonce)}"' in headers["Authorization"]
                assert b"356789012345672" in data
                return _Resp(f"""<FUSMsg><FUSBody><Results><Status>200</Status>
                  <LATEST_FW_VERSION><Data>{latest}</Data></LATEST_FW_VERSION></Results>
                  <Put><BINARY_NAME><Data>SM-S928B_EUX_S928BXXU4BYC1.zip.enc4</Data></BINARY_NAME>
                  <BINARY_BYTE_SIZE><Data>{len(encrypted)}</Data></BINARY_BYTE_SIZE>
                  <MODEL_PATH><Data>/neofus/9/</Data></MODEL_PATH>
                  <LOGIC_VALUE_FACTORY><Data>{logic_value}</Data></LOGIC_VALUE_FACTORY></Put></FUSBody></FUSMsg>""")
            return _Resp("", {"NONCE": enc_nonce})

        def get(self, url, headers, stream, timeout):
            # slashes must NOT be URL-encoded, or Samsung answers 404
            assert url.endswith("?file=/neofus/9/SM-S928B_EUX_S928BXXU4BYC1.zip.enc4")
            return _Resp(body=encrypted, headers={"Content-MD5": base64.b64encode(hashlib.md5(encrypted).digest()).decode()})

    c = fus.FUSClient(session=Session())
    info = c.binary_inform("S928BXXU4BYC1", "sm s928b", "eux", "356789012345672")
    assert info.size == len(encrypted) and info.model == "SM-S928B"
    dest = str(tmp_path / info.filename)
    c.download(info, dest)
    fus.decrypt_file(dest, dest[:-5], info.decryption_key)
    assert open(dest[:-5], "rb").read() == plain


def test_fus_status_error():
    class Session:
        def post(self, url, data, headers, timeout):
            if url.endswith("Inform.do"):
                return _Resp("<FUSMsg><FUSBody><Results><Status>408</Status></Results></FUSBody></FUSMsg>")
            enc = base64.b64encode(fus.aes_cbc_encrypt(b"Qwertyuiop123456", fus._KEY_1.encode())).decode()
            return _Resp("", {"NONCE": enc})

    c = fus.FUSClient(session=Session())
    with pytest.raises(fus.FUSError, match="no longer serves"):
        c.binary_inform("S928BXXU3AXK1", "SM-S928B", "EUX", "356789012345672")


# ---------------------------------------------------------------- flash straight from the official .zip

def _firmware_zip(tmp_path, blob, compress=None):
    import zipfile

    sboot, boot = os.urandom(50_000), os.urandom(2_000_000)
    d = tmp_path / "parts"
    d.mkdir()
    bl = _make_tar_md5(d / "BL_S928BXXU4BYC1_a.tar.md5", {"sboot.bin": sboot})
    ap = _make_tar_md5(d / "AP_S928BXXU4BYC1_a.tar.md5", {"boot.img.lz4": lz4.frame.compress(boot)})
    home = _make_tar_md5(d / "HOME_CSC_OXM_S928BOXM4BYC1_a.tar.md5", {"cache.img": b"h" * 777})
    csc = _make_tar_md5(d / "CSC_OXM_S928BOXM4BYC1_a.tar.md5", {"cache.img": b"w" * 555, "x.pit": blob})
    zp = tmp_path / "SM-S928B_2_20250301_S928BXXU4BYC1.zip"
    with zipfile.ZipFile(zp, "w", compress or zipfile.ZIP_STORED) as z:
        for f in (bl, ap, home, csc):
            z.write(f, f.name)
    return str(zp), sboot, boot


@pytest.mark.parametrize("compressed", [False, True])
def test_flash_from_zip(tmp_path, compressed):
    import zipfile

    entries = [pit.PitEntry(0, 2, 10, 5, 1, 0, 0, 0, 0, "BOOTLOADER", "sboot.bin", ""),
               pit.PitEntry(0, 2, 20, 5, 1, 0, 0, 0, 0, "BOOT", "boot.img", ""),
               pit.PitEntry(0, 2, 40, 5, 1, 0, 0, 0, 0, "CACHE", "cache.img", "")]
    blob = pit.build_pit(entries)
    zp, sboot, boot = _firmware_zip(tmp_path, blob, zipfile.ZIP_DEFLATED if compressed else None)
    pkg = package.FirmwarePackage.load(zp)
    assert set(pkg.files) == {"BL", "AP", "HOME_CSC", "CSC"}
    assert pkg.ap_build == "S928BXXU4BYC1"
    for keep, expect in ((True, b"h" * 777), (False, b"w" * 555)):
        plan = pkg.plan(keep_data=keep)
        odin.verify_packages(plan, lambda s: None)
        fake = FakeBootloader(blob)
        odin.flash(plan, fake, lambda s: None)
        assert fake.partitions[10] == sboot and fake.partitions[20] == boot
        assert fake.partitions[40] == expect


def test_encrypted_file_is_refused(tmp_path):
    p = tmp_path / "x.zip.enc4"
    p.write_bytes(b"\0" * 32)
    with pytest.raises(package.PackageError, match="still encrypted"):
        package.FirmwarePackage.load(str(p))


def test_fetch_firmware_leaves_only_zip(tmp_path, monkeypatch):
    from Cryptodome.Cipher import AES

    plain = os.urandom(70_000)
    info = fus.BinaryInfo("SM-S928B", "EUX", "S928BXXU4BYC1/S928BOXM4BYC1/S928BXXU4BYC1/S928BXXU4BYC1",
                          "SM-S928B_EUX.zip.enc4", "/p/", 0, "abcdefghijklmnop")
    enc = AES.new(info.decryption_key, AES.MODE_ECB).encrypt(fus._pad(plain))

    class C:
        def download(self, inf, dest, progress=None, cancel=None):
            open(dest, "wb").write(enc)

    out = fus.fetch_firmware(C(), info, str(tmp_path))
    assert sorted(os.listdir(tmp_path)) == ["SM-S928B_EUX.zip"]
    assert open(out, "rb").read() == plain


def test_wrong_model_and_mixed_packages_are_refused(tmp_path):
    for n in ("BL_S928BXXU4BYC1_a.tar.md5", "AP_S928BXXU4BYC1_a.tar.md5", "CP_S928BXXU4BYC1_a.tar.md5",
              "CSC_OXM_S928BOXM4BYC1_a.tar.md5", "HOME_CSC_OXM_S928BOXM4BYC1_a.tar.md5"):
        (tmp_path / n).write_bytes(b"")
    pkg = package.FirmwarePackage.from_folder(str(tmp_path))
    assert pkg.model_problem("SM-S928B") is None
    assert pkg.model_problem(None) is None
    assert "different phone" in pkg.model_problem("SM-S921B")
    (tmp_path / "CP_S928BXXU4BYC1_a.tar.md5").unlink()
    (tmp_path / "CP_S921BXXU4BYC1_a.tar.md5").write_bytes(b"")
    mixed = package.FirmwarePackage.from_folder(str(tmp_path))
    assert "not from the same firmware" in mixed.model_problem(None)


def test_plan_never_mixes_csc_files(tmp_path):
    for n in ("BL_S928BXXU4BYC1_a.tar.md5", "AP_S928BXXU4BYC1_a.tar.md5",
              "CSC_OXM_S928BOXM4BYC1_a.tar.md5", "HOME_CSC_OXM_S928BOXM4BYC1_a.tar.md5",
              "USERDATA_S928BXXU4BYC1_a.tar.md5"):
        (tmp_path / n).write_bytes(b"")
    pkg = package.FirmwarePackage.from_folder(str(tmp_path))
    keep = dict(pkg.plan(keep_data=True))
    wipe = dict(pkg.plan(keep_data=False))
    assert set(keep) == {"BL", "AP", "HOME_CSC"} and keep["HOME_CSC"].name.startswith("HOME_CSC_")
    assert set(wipe) == {"BL", "AP", "CSC"} and wipe["CSC"].name.startswith("CSC_")


def test_model_with_dual_sim_suffix():
    assert versions.normalize_model("SM-S928B/DS") == "SM-S928B"
    assert versions.normalize_model("sm-a556e/dsn") == "SM-A556E"


def test_download_404_retries_then_explains(tmp_path):
    enc_nonce = base64.b64encode(fus.aes_cbc_encrypt(b"Qwertyuiop123456", fus._KEY_1.encode())).decode()

    class Session:
        gets = 0

        def post(self, url, data, headers, timeout):
            return _Resp("", {"NONCE": enc_nonce})

        def get(self, url, headers, stream, timeout):
            Session.gets += 1
            r = _Resp(status=404)
            r.close = lambda: None
            return r

    c = fus.FUSClient(session=Session())
    info = fus.BinaryInfo("SM-S928B", "EUX", "V", "SM-S928B_2_20250301123456_abcdefghij.zip.enc4", "/p/", 100, "x" * 16)
    with pytest.raises(fus.FUSError, match="didn't hand out"):
        c.download(info, str(tmp_path / "f.zip.enc4"))
    assert Session.gets == 2  # retried once with a fresh session


def test_errors_are_plain_english():
    import errno as _errno

    import requests

    from bitfire.errors import explain

    cases = [
        requests.ConnectionError("HTTPSConnectionPool(host='x'): Max retries exceeded"),
        requests.HTTPError("404 Client Error: Not Found for url: http://x", response=_Resp(status=404)),
        OSError(_errno.ENOSPC, "No space left on device"),
        PermissionError(13, "Permission denied"),
        odin.OdinError("Send part 3/7: phone sent 0 bytes instead of 8"),
        odin.OdinError("Write SUPER (2/9) failed (phone error -5, auth / signature)"),
        ValueError("Not a PIT (bad magic)"),
    ]
    for e in cases:
        msg, details = explain(e)
        assert details
        for jargon in ("Client Error", "HTTPSConnectionPool", "errno", "bad magic", "instead of 8", "Errno", "url:"):
            assert jargon not in msg, (e, msg)
    assert "internet" in explain(cases[0])[0]
    assert "disk space" in explain(cases[2])[0]
    assert "signed" in explain(cases[5])[0]
