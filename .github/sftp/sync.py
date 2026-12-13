"""Deploy the tested manifest; stage replacements, verify them, and never delete public files."""
import hashlib, os, re, secrets, subprocess, sys
from pathlib import Path
repo, work = (Path(s).resolve() for s in sys.argv[1:3])
root, client = sys.argv[3:5]
os.chdir(work)
fixture = os.environ.get("SFTP_LOCAL_FIXTURE") == "1"
assert fixture or re.fullmatch(r"/home/u[0-9]+/domains/aipracticelab\.org/public_html",root)

def digest(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def batch(commands,label):
    result=subprocess.run([client],input="\n".join(commands+["bye"])+"\n",text=True,capture_output=True,timeout=155)
    if result.returncode:
        raise RuntimeError("SFTP step failed: "+label)
    return result.stdout+result.stderr

def still_current():
    if not fixture:
        ref=subprocess.check_output(["git","ls-remote","--heads","https://github.com/TimothyPayne/fedoralinuxlab.git","refs/heads/main"],text=True,timeout=15).split()
        if not ref or ref[0]!=os.environ.get("GITHUB_SHA"):
            raise RuntimeError("Main advanced; stopping before further writes.")

def read_paths(items,label):
    local=work/label
    local.mkdir()
    logs=batch([f'-get "{p}" "{local/i}"' for i,p in items],label)
    result={}
    for i,p in items:
        f=local/i
        if f.is_file():
            result[i]=digest(f)
        elif f'File "{p}" not found.' in logs or f'stat {p}: No such file or directory' in logs:
            result[i]=None
        else:
            raise RuntimeError("Remote read was ambiguous during "+label+".")
    return result

entries={}
for i,row in enumerate((work/"manifest").read_text().splitlines()):
    path, size, checksum=row.split("\t")
    assert re.fullmatch(r"[.A-Za-z0-9_/-]+",path) and not path.startswith("/") and ".." not in Path(path).parts
    p=repo/path
    assert not p.is_symlink() and p.is_file() and p.stat().st_size==int(size) and digest(p)==checksum
    entries[str(i)]=(path,checksum)
assert entries and len({p for p,h in entries.values()})==len(entries)
remote={i:root+"/"+p for i,(p,h) in entries.items()}
current=read_paths(list(remote.items()),"before")
changed=[i for i,(p,h) in entries.items() if current[i]!=h]
print(f"PLAN: {len(entries)-len(changed)} unchanged, {len(changed)} upload(s), 0 deletions.",flush=True)
for i in changed:
    print(("WOULD ADD: " if current[i] is None else "WOULD UPDATE: ")+entries[i][0],flush=True)
if os.environ.get("EXPECT_NO_CHANGES")=="1" and changed:
    raise SystemExit("Cutover expects no content changes. No files were uploaded.")
if not changed:
    print("The full public manifest already matches the host. No writes needed.")
    sys.exit(0)
still_current()
suffix=secrets.token_hex(8)
staged={i:str(Path(remote[i]).parent/f".apl-sftp-{suffix}-{i}.tmp") for i in changed}
try:
    ops=[]
    for i in changed:
        ops.extend([f'put "{repo/entries[i][0]}" "{staged[i]}"', f'chmod 644 "{staged[i]}"'])
    batch(ops,"stage files")
    verify=read_paths(list(staged.items()),"stage")
    if any(verify[i]!=entries[i][1] for i in changed):
        raise RuntimeError("Staged content did not match; no public paths replaced.")
    verify=read_paths([(i,remote[i]) for i in changed],"pre-replace")
    if any(verify[i]!=current[i] for i in changed):
        raise RuntimeError("A live file changed during staging; no public paths replaced.")
    still_current()
    batch([f'rename "{staged[i]}" "{remote[i]}"' for i in changed],"replace public files")
    verify=read_paths([(i,remote[i]) for i in changed],"after")
    if any(verify[i]!=entries[i][1] for i in changed):
        raise RuntimeError("A live file did not verify; inspect before retrying.")
    print(f"Verified {len(changed)} uploaded public file(s) over SFTP. Zero live files deleted.")
finally:
    try:
        batch([f'-rm "{staged[i]}"' for i in changed],"temporary cleanup")
    except Exception:
        print("Temporary staging cleanup could not be verified.",file=sys.stderr)
