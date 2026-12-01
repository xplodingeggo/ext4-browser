# ext4-browser

Tiny read-only GUI to browse and extract files from a Linux ext2/3/4 partition on Windows (dual-boot, no paid tools).

    pip install -r requirements.txt
    python ext4gui.py      # run from an Administrator shell (raw disk access)

Auto-detects ext partitions, lazy-loads the tree, extracts files/folders. Symlinks are skipped. Never writes to the disk.
