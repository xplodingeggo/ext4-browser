"""Read-only ext4 browser for Windows. Run as Administrator (raw disk access)."""
import json, os, subprocess, threading, tkinter as tk
from tkinter import filedialog, messagebox, ttk

import ext4

CHUNK = 1 << 20
DIR, REG = ext4.enum.EXT4_FT.DIR, ext4.enum.EXT4_FT.REG_FILE


class Part:
    """Read-only, sector-aligned file-like view of one partition of a physical disk."""

    def __init__(self, disk, off, size):
        self.f = open(rf"\\.\PhysicalDrive{disk}", "rb", buffering=0)
        self.off, self.size, self.pos = off, size, 0

    def seek(self, p, w=0):
        self.pos = p if w == 0 else (self.pos + p if w == 1 else self.size + p)
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        if n < 0:
            n = self.size - self.pos
        a = (self.off + self.pos) // 512 * 512
        skip = self.off + self.pos - a
        self.f.seek(a)
        b = self.f.read((skip + n + 511) // 512 * 512)[skip:skip + n]
        self.pos += len(b)
        return b

    def peek(self, n=1):
        p = self.pos
        b = self.read(n)
        self.pos = p
        return b


def find_ext_partitions():
    ps = ("Get-Partition | Select DiskNumber,PartitionNumber,Offset,Size | ConvertTo-Json")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, check=True).stdout
    found = []
    for p in json.loads(out):
        try:
            part = Part(p["DiskNumber"], p["Offset"], p["Size"])
            part.seek(1080)
            if part.read(2) == b"\x53\xef":  # ext2/3/4 superblock magic
                found.append((f"Disk {p['DiskNumber']} part {p['PartitionNumber']} "
                              f"({p['Size'] / 1e9:.0f} GB)", part))
        except OSError:
            pass
    return found


def entries(vol, path):
    for e, ft in vol.inode_at(path).opendir():
        n = e.name_str
        if n not in (".", ".."):
            yield n, ft


def copy_tree(vol, path, dest, log):
    """Copy a file or directory out of the volume; symlinks and specials are skipped."""
    node = vol.inode_at(path)
    if isinstance(node, ext4.Directory):
        os.makedirs(dest, exist_ok=True)
        for n, ft in entries(vol, path):
            if ft in (DIR, REG):
                copy_tree(vol, path.rstrip("/") + "/" + n, os.path.join(dest, n), log)
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    src = node.open()
    with open(dest, "wb") as o:
        while chunk := src.read(CHUNK):
            o.write(chunk)
    log(path)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ext4 browser (read-only)")
        self.geometry("720x560")
        self.vol = None
        self.parts = find_ext_partitions()
        if not self.parts:
            messagebox.showerror("ext4 browser", "No ext2/3/4 partition found. Run as Administrator.")
            self.destroy()
            return
        top = ttk.Frame(self)
        top.pack(fill="x", padx=6, pady=6)
        self.combo = ttk.Combobox(top, values=[n for n, _ in self.parts], state="readonly")
        self.combo.current(0)
        self.combo.pack(side="left", fill="x", expand=True)
        ttk.Button(top, text="Open", command=self.open_part).pack(side="left", padx=4)
        ttk.Button(top, text="Extract selected to…", command=self.extract).pack(side="left")
        self.tree = ttk.Treeview(self, columns=(), show="tree", selectmode="extended")
        self.tree.pack(fill="both", expand=True, padx=6)
        self.tree.bind("<<TreeviewOpen>>", self.expand)
        self.status = ttk.Label(self, text="")
        self.status.pack(fill="x", padx=6, pady=4)
        self.open_part()

    def open_part(self):
        self.vol = ext4.Volume(self.parts[self.combo.current()][1], offset=0)
        self.tree.delete(*self.tree.get_children())
        self.add_node("", "/", "/")

    def add_node(self, parent, path, label, is_dir=True):
        iid = self.tree.insert(parent, "end", iid=path, text=label)
        if is_dir:
            self.tree.insert(iid, "end", iid=path + "\0stub", text="…")

    def expand(self, _):
        iid = self.tree.focus()
        stub = iid + "\0stub"
        if not self.tree.exists(stub):
            return
        self.tree.delete(stub)
        for n, ft in sorted(entries(self.vol, iid), key=lambda x: (x[1] != DIR, x[0].lower())):
            if ft in (DIR, REG):
                self.add_node(iid, iid.rstrip("/") + "/" + n, n, ft == DIR)

    def extract(self):
        sel = self.tree.selection()
        dest = filedialog.askdirectory(title="Extract to")
        if not sel or not dest:
            return
        def work():
            try:
                for p in sel:
                    copy_tree(self.vol, p, os.path.join(dest, os.path.basename(p.rstrip("/")) or "root"),
                              lambda f: self.status.config(text=f))
                self.status.config(text=f"Done: {len(sel)} item(s) -> {dest}")
            except Exception as e:
                self.status.config(text=f"Error: {e}")
        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
