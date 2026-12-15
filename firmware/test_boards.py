"""boards.py without QEMU: how big the emulated flash is made, and how a Node is stopped.

boot() is run against a stand-in for qemu-system-xtensa (a Python script) that records its
arguments and, like QEMU, finishes in order on SIGTERM (QEMU then runs its exit notifiers:
the logic analyzer's la-file is flushed by one).
"""
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boards  # noqa: E402

MB = 1 << 20


def image(size_code, length=0x1000, magic=0xE9):
    """A merged image: an ESP bootloader header at 0 whose byte 3 asks for 1 MB << code."""
    head = bytes([magic, 0x03, 0x02, (size_code << 4) | 0x0F])
    return head + b"\x00" * (length - len(head))


# ---------------------------------------------------------------------------------------
# What the image's header asks for

@pytest.mark.parametrize("code,size", [(0, 1 * MB), (1, 2 * MB), (2, 4 * MB), (3, 8 * MB),
                                       (4, 16 * MB)])
def test_image_flash_size_reads_header_byte_3(code, size):
    assert boards.image_flash_size(image(code)) == size


def test_image_flash_size_without_a_bootloader_header():
    assert boards.image_flash_size(image(3, magic=0x00)) is None
    assert boards.image_flash_size(b"\xe9\x03") is None


# ---------------------------------------------------------------------------------------
# The chip's size

def test_header_8mb_gets_an_8mb_chip():
    # The defect: a 388 KB image built for an 8 MB DevKitC-1-N8 was put on a 4 MB chip
    # and ESP-IDF's spi_flash aborted ("Detected size(4096k) smaller than ... (8192k)")
    assert boards.flash_chip_size(image(3, length=388160)) == 8 * MB


def test_small_headers_keep_the_4mb_floor():
    assert boards.flash_chip_size(image(1)) == 4 * MB
    assert boards.flash_chip_size(image(2)) == 4 * MB


def test_no_header_sizes_by_length_as_before():
    assert boards.flash_chip_size(b"\xff" * 100) == 4 * MB
    assert boards.flash_chip_size(b"\xff" * (5 * MB)) == 8 * MB
    assert boards.flash_chip_size(b"\xff" * (8 * MB)) == 8 * MB


def test_explicit_size_wins_over_the_header():
    # A fixed-flash board keeps its size, so a too-big image fails as on the real board
    assert boards.flash_chip_size(image(3), 4 * MB) == 4 * MB
    assert boards.flash_chip_size(image(2), "16MB") == 16 * MB
    assert boards.flash_chip_size(image(2), "2 mb") == 2 * MB


@pytest.mark.parametrize("bad", ["8", "8 MiB", "eight MB"])
def test_explicit_size_must_be_bytes_or_mb(bad):
    with pytest.raises(ValueError):
        boards.flash_chip_size(image(2), bad)


def test_sizes_qemu_cannot_take_are_refused():
    with pytest.raises(ValueError):
        boards.flash_chip_size(image(2), 3 * MB)
    with pytest.raises(ValueError):
        boards.flash_chip_size(image(5))            # A 32 MB header: no such QEMU flash


def test_an_image_bigger_than_the_chip_is_refused():
    with pytest.raises(ValueError):
        boards.flash_chip_size(b"\xff" * (5 * MB), 4 * MB)


def test_supermini_flash_is_its_module():
    assert boards.BOARD_FLASH["esp32s3-supermini"] == 4 * MB


# ---------------------------------------------------------------------------------------
# boot() and Node.stop() against a stand-in QEMU

FAKE_QEMU = textwrap.dedent("""\
    import os, signal, sys, time
    out = os.environ["FAKE_QEMU_OUT"]
    with open(out + ".args", "w") as f:
        f.write("\\n".join(sys.argv[1:]))
    if os.environ.get("FAKE_QEMU_IGNORE_TERM"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    else:
        def term(*_):
            open(out + ".exit", "w").write("exit notifiers ran")   # As QEMU's atexit
            sys.exit(0)
        signal.signal(signal.SIGTERM, term)
    open(out + ".ready", "w").close()
    while True:
        time.sleep(0.05)
    """)


@pytest.fixture
def fake_qemu(tmp_path, monkeypatch):
    script = tmp_path / "fake_qemu.py"
    script.write_text(FAKE_QEMU)
    launcher = tmp_path / "qemu-system-xtensa"
    launcher.write_text("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, script))
    launcher.chmod(0o755)
    monkeypatch.setattr(boards, "QEMU", str(launcher))
    monkeypatch.setattr(boards, "QEMU_BIOS", None)
    out = tmp_path / "fake"
    monkeypatch.setenv("FAKE_QEMU_OUT", str(out))
    return out


def wait_for_file(path, timeout=10):
    end = time.time() + timeout
    while not os.path.exists(path):
        assert time.time() < end, "the stand-in QEMU didn't start"
        time.sleep(0.02)


def boot_image(tmp_path, data, board="esp32s3-devkitc", **kw):
    flash = tmp_path / "flash-in.bin"
    flash.write_bytes(data)
    work = tmp_path / "run"
    work.mkdir(exist_ok=True)
    node = boards.boot(board, str(flash), str(work), **kw)
    return node, work / "node-flash.bin"


def test_boot_pads_to_the_header_size(tmp_path, fake_qemu):
    node, img = boot_image(tmp_path, image(3, length=388160))
    try:
        assert os.path.getsize(img) == 8 * MB
        with open(img, "rb") as f:
            head = f.read(388160)
            f.seek(388160)
            assert set(f.read(4096)) == {0xFF}                   # Erased flash after it
        assert head == image(3, length=388160)
    finally:
        node.stop()


def test_boot_on_supermini_keeps_4mb(tmp_path, fake_qemu):
    node, img = boot_image(tmp_path, image(3), board="esp32s3-supermini")
    try:
        assert os.path.getsize(img) == 4 * MB
    finally:
        node.stop()


def test_boot_flash_size_argument(tmp_path, fake_qemu):
    node, img = boot_image(tmp_path, image(2), flash_size="16MB")
    try:
        assert os.path.getsize(img) == 16 * MB
    finally:
        node.stop()


def test_stop_lets_qemu_run_its_exit_notifiers(tmp_path, fake_qemu):
    node, _ = boot_image(tmp_path, image(2))
    wait_for_file(str(fake_qemu) + ".ready")
    node.stop()
    assert node.proc.returncode == 0                             # Not -SIGKILL
    assert os.path.exists(str(fake_qemu) + ".exit")


def test_stop_kills_a_qemu_that_does_not_end(tmp_path, fake_qemu, monkeypatch):
    monkeypatch.setenv("FAKE_QEMU_IGNORE_TERM", "1")
    node, _ = boot_image(tmp_path, image(2))
    wait_for_file(str(fake_qemu) + ".ready")
    start = time.time()
    node.stop(timeout=0.5)
    assert node.proc.returncode == -signal.SIGKILL
    assert time.time() - start < 5


def test_stop_after_qemu_already_ended(tmp_path, fake_qemu):
    node, _ = boot_image(tmp_path, image(2))
    wait_for_file(str(fake_qemu) + ".ready")
    node.proc.send_signal(signal.SIGTERM)
    node.proc.wait(10)
    node.stop()                                                  # Nothing left to end
    assert node.proc.returncode == 0
