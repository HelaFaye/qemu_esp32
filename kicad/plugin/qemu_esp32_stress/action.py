"""The KiCad PCB editor's action: run firmware on this board in qemu_esp32 under a stress
profile, and show the verdict without leaving KiCad.

Uses KiCad's SWIG `pcbnew.ActionPlugin` interface. The run itself happens in a separate
Python (kicad/stressrun.py), on the board file as last saved.
"""
import json
import os
import subprocess
import tempfile
import threading

import pcbnew
import wx

from . import core


class StressAction(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "qemu_esp32: run firmware under stress"
        self.category = "Simulation"
        self.description = ("Boot a firmware image on this board in qemu_esp32 with a stress "
                            "profile (bus noise, pin glitches) and show the verdict.")
        self.show_toolbar_button = True
        icon = os.path.join(os.path.dirname(__file__), "icon.png")
        self.icon_file_name = icon if os.path.exists(icon) else ""

    def Run(self):
        board = pcbnew.GetBoard()
        path = board.GetFileName() if board else ""
        parent = wx.GetActiveWindow()
        if not path:
            wx.MessageBox("Save the board first: the run uses the saved file.", self.name,
                          wx.OK | wx.ICON_INFORMATION, parent)
            return
        settings = core.load_settings(path)
        flash = self._pick(parent, "Firmware image (merged flash .bin)", settings.get("flash"),
                           "Flash images (*.bin)|*.bin|All files|*")
        if not flash:
            return
        profile = self._pick(parent, "Stress profile (.json)", settings.get("profile"),
                             "Stress profiles (*.json)|*.json|All files|*")
        if not profile:
            return
        settings.update({"flash": flash, "profile": profile})
        core.save_settings(path, settings)
        workdir = tempfile.mkdtemp(prefix="kicad-stress-")
        out = os.path.join(workdir, "result.json")
        try:
            cmd = core.build_command(core.repo_root(), settings.get("python"), path, flash,
                                     profile, out, workdir)
            env = core.run_environment(os.environ, settings)
        except ValueError as e:
            wx.MessageBox(str(e), self.name, wx.OK | wx.ICON_ERROR, parent)
            return
        busy = wx.ProgressDialog(self.name, "Running %s on %s ..." % (os.path.basename(flash),
                                 os.path.basename(path)), parent=parent,
                                 style=wx.PD_APP_MODAL | wx.PD_ELAPSED_TIME)
        busy.Pulse()

        def work():
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
            try:
                with open(out, encoding="utf-8") as f:
                    result = json.load(f)
            except (OSError, ValueError):
                result = {"pass": False, "reasons": ["stressrun.py gave no result (exit %d)"
                                                     % proc.returncode],
                          "log_tail": (proc.stdout + proc.stderr).splitlines()[-40:],
                          "workdir": workdir}
            wx.CallAfter(self._show, parent, busy, result)

        threading.Thread(target=work, daemon=True).start()

    def _pick(self, parent, title, default, wildcard):
        start = os.path.dirname(default) if default else ""
        with wx.FileDialog(parent, title, defaultDir=start,
                           defaultFile=os.path.basename(default) if default else "",
                           wildcard=wildcard, style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            return dlg.GetPath() if dlg.ShowModal() == wx.ID_OK else None

    def _show(self, parent, busy, result):
        busy.Destroy()
        title = "%s: %s" % (self.name, "PASS" if result.get("pass") else "FAIL")
        dlg = ResultDialog(parent, title, core.summarize(result), core.screen_entries(result))
        dlg.ShowModal()
        dlg.Destroy()


class ResultDialog(wx.Dialog):
    """The verdict as text, and each captured screen as an image under it."""

    def __init__(self, parent, title, text, screens):
        wx.Dialog.__init__(self, parent, title=title, size=(780, 640),
                           style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        outer = wx.BoxSizer(wx.VERTICAL)
        box = wx.TextCtrl(self, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL)
        box.SetFont(wx.Font(9, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL))
        outer.Add(box, 1, wx.EXPAND | wx.ALL, 8)
        if screens:
            pane = wx.ScrolledWindow(self, style=wx.HSCROLL)
            pane.SetScrollRate(16, 0)
            row = wx.BoxSizer(wx.HORIZONTAL)
            for label, path, (w, h) in screens:
                col = wx.BoxSizer(wx.VERTICAL)
                image = wx.Image(path, wx.BITMAP_TYPE_PNG).Scale(w, h, wx.IMAGE_QUALITY_NEAREST)
                col.Add(wx.StaticBitmap(pane, bitmap=wx.Bitmap(image)), 0, wx.ALL, 4)
                col.Add(wx.StaticText(pane, label=label), 0, wx.LEFT | wx.RIGHT, 4)
                row.Add(col, 0, wx.ALL, 4)
            pane.SetSizer(row)
            pane.SetMinSize((-1, max(h for _, _, (_, h) in screens) + 48))
            outer.Add(pane, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        outer.Add(self.CreateButtonSizer(wx.OK), 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(outer)
