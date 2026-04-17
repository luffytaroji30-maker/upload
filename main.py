import os
import sys
import tarfile
import stat
import paramiko
import tempfile
import shutil

# --- Config ---
SFTP_HOST = "wing125.panel.godlike.host"
SFTP_PORT = 2022
SFTP_USER = "ey7wfvgx.db598b72"
SFTP_PASS = "Luffy@0101"
ARCHIVE_PATH = "/62750d81-97de-42c9-bdea-0c5e717f2cb3.tar.gz"
UPLOAD_BASE = os.environ.get("UPLOAD_BASE", "/")  # where to upload extracted files
DELETE_ARCHIVE = False


def get_sftp_client():
    transport = paramiko.Transport((SFTP_HOST, SFTP_PORT))
    transport.connect(username=SFTP_USER, password=SFTP_PASS)
    return paramiko.SFTPClient.from_transport(transport), transport


def download_archive(sftp, local_path):
    remote_size = sftp.stat(ARCHIVE_PATH).st_size
    print(f"Downloading {ARCHIVE_PATH} ({remote_size / (1024**3):.2f} GB)...")

    downloaded = [0]

    def progress(transferred, total):
        downloaded[0] = transferred
        pct = (transferred / total) * 100
        print(f"\r  Progress: {pct:.1f}% ({transferred / (1024**3):.2f} GB)", end="", flush=True)

    sftp.get(ARCHIVE_PATH, local_path, callback=progress)
    print(f"\nDownload complete: {local_path}")


def extract_archive(local_archive, extract_dir):
    print(f"Extracting {local_archive} to {extract_dir}...")
    with tarfile.open(local_archive, "r:gz") as tar:
        # Security: prevent path traversal
        for member in tar.getmembers():
            member_path = os.path.join(extract_dir, member.name)
            abs_extract = os.path.realpath(extract_dir)
            abs_member = os.path.realpath(member_path)
            if not abs_member.startswith(abs_extract):
                print(f"WARNING: Skipping dangerous path: {member.name}")
                continue
        tar.extractall(path=extract_dir, filter="data")
    print("Extraction complete.")


def upload_recursive(sftp, local_dir, remote_base):
    """Upload all files from local_dir to remote_base on SFTP."""
    file_count = 0
    for root, dirs, files in os.walk(local_dir):
        rel_root = os.path.relpath(root, local_dir)
        if rel_root == ".":
            remote_dir = remote_base
        else:
            remote_dir = remote_base.rstrip("/") + "/" + rel_root.replace("\\", "/")

        # Create remote directory if it doesn't exist
        _mkdir_p(sftp, remote_dir)

        for fname in files:
            local_file = os.path.join(root, fname)
            remote_file = remote_dir.rstrip("/") + "/" + fname
            file_size = os.path.getsize(local_file)
            print(f"  Uploading: {remote_file} ({file_size / (1024**2):.1f} MB)")
            sftp.put(local_file, remote_file)
            file_count += 1

    return file_count


def _mkdir_p(sftp, remote_dir):
    """Recursively create remote directories."""
    dirs_to_create = []
    current = remote_dir
    while current and current != "/":
        try:
            sftp.stat(current)
            break
        except FileNotFoundError:
            dirs_to_create.append(current)
            current = "/".join(current.rstrip("/").split("/")[:-1]) or "/"

    for d in reversed(dirs_to_create):
        try:
            sftp.mkdir(d)
            print(f"  Created remote dir: {d}")
        except IOError:
            pass  # may already exist from race condition


def main():
    VOLUME_DIR = "/data"
    local_archive = os.path.join(VOLUME_DIR, "archive.tar.gz")
    extract_dir = os.path.join(VOLUME_DIR, "extracted")
    os.makedirs(extract_dir, exist_ok=True)

    print("=" * 60)
    print("SFTP Archive Download -> Extract -> Upload")
    print("=" * 60)
    print(f"Host: {SFTP_HOST}:{SFTP_PORT}")
    print(f"Archive: {ARCHIVE_PATH}")
    print(f"Upload to: {UPLOAD_BASE}")
    print(f"Volume: {VOLUME_DIR}")
    print()

    # Step 1: Download (skip if already downloaded)
    if os.path.exists(local_archive):
        size = os.path.getsize(local_archive)
        print(f"[1/3] Archive already exists on volume ({size / (1024**3):.2f} GB), skipping download.")
    else:
        print("[1/3] Connecting and downloading archive to volume...")
        sftp, transport = get_sftp_client()
        download_archive(sftp, local_archive)
        sftp.close()
        transport.close()

    # Step 2: Extract (skip if already extracted)
    if os.listdir(extract_dir):
        top_items = os.listdir(extract_dir)
        print(f"[2/3] Already extracted on volume ({len(top_items)} top-level items), skipping extraction.")
    else:
        print(f"\n[2/3] Extracting archive...")
        extract_archive(local_archive, extract_dir)
        print("Extraction complete.")

    # List what was extracted
    top_items = os.listdir(extract_dir)
    print(f"Extracted {len(top_items)} top-level items: {top_items[:10]}{'...' if len(top_items) > 10 else ''}")

    # Step 3: Upload
    print(f"\n[3/3] Uploading extracted files to {UPLOAD_BASE}...")
    sftp, transport = get_sftp_client()
    count = upload_recursive(sftp, extract_dir, UPLOAD_BASE)
    print(f"\nUpload complete! {count} files uploaded.")

    # Optional: delete archive from SFTP
    if DELETE_ARCHIVE:
        print(f"Deleting remote archive: {ARCHIVE_PATH}")
        sftp.remove(ARCHIVE_PATH)

    sftp.close()
    transport.close()

    print("\n" + "=" * 60)
    print("ALL DONE!")
    print("Files persist on volume at /data — restart to retry upload without re-downloading.")
    print("=" * 60)


if __name__ == "__main__":
    main()
