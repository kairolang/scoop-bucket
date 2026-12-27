#!/usr/bin/env python3
"""Bring this repository to the newest published Kairo release.

    python3 -I update.py

The repository holds one file for its package manager. When kairolang/kairo has a newer release, this checks its
SHA256SUMS against the digests GitHub gives for the assets and rewrites that file. With nothing newer it writes
nothing; when anything is off it writes nothing and exits with status 1.
"""
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

DESC = "Statically typed systems language for C and C++ interop"
HOME = "https://www.kairolang.org/"
REPO = "https://github.com/kairolang/kairo"
LICENSE = "Apache-2.0 WITH AdditionRef-Kairo-Runtime-exception"
# The archive's llvm-*, wasm-ld and wasm-component-ld stay off PATH: distributions' own llvm and
# lld packages own those names in /usr/bin.
TOOLS = ["kairo", "kcc", "kld", "kfmt", "ksys", "kals"]
UNIX_TOOLS = TOOLS + ["kairo-gdb", "kairo-lldb"]

API = "https://api.github.com/repos/kairolang/kairo/releases/latest"


def read_sums(text):
    """{archive name: sha256} of a SHA256SUMS file."""
    sha = {}
    for line in text.splitlines():
        digest, name = line.split()
        sha[name.lstrip("*")] = digest
    return sha


def hosts(version, sha, sums):
    def host(triple):
        """(archive name, url, sha256) of one host's archive; a missing one stops the script."""
        ext = "zip" if "windows" in triple or "apple" in triple else "tar.xz"
        name = f"kairo-{version}-{triple}.{ext}"
        if name not in sha:
            sys.exit(f"{name} is not in {sums}")
        return name, f"{REPO}/releases/download/v{version}/{name}", sha[name]

    return host


def homebrew(version, host):
    def block(system, arm, intel):
        rows = []
        for cpu, triple in (("arm", arm), ("intel", intel)):
            _, url, digest = host(triple)
            rows.append(f'    on_{cpu} do\n      url "{url}"\n      sha256 "{digest}"\n    end')
        return f"  on_{system} do\n" + "\n".join(rows) + "\n  end"

    mac = block("macos", "arm64-apple-macosx11.0", "x86_64-apple-macosx10.15")
    linux = block("linux", "aarch64-linux-musl", "x86_64-linux-musl")
    return f'''class Kairo < Formula
  desc "{DESC}"
  homepage "{HOME}"
  license :cannot_represent # Apache-2.0 with the Kairo Runtime Library Exception

  livecheck do
    url :stable
    strategy :github_latest
  end

{mac}
{linux}

  # The sysroots hold empty directories and .la files that the cleaner would delete.
  skip_clean "libexec"

  def install
    libexec.install Dir["*"]
    %w[{" ".join(UNIX_TOOLS)}].each do |tool|
      bin.install_symlink libexec/"bin"/tool
    end
  end

  test do
    (testpath/"hi.k").write "fn main() -> i32 {{\\n    return 0;\\n}}\\n"
    system bin/"kairo", "hi.k", "-o", "hi-kairo"
    system "./hi-kairo"
    (testpath/"hi.c").write "int main(void) {{ return 0; }}\\n"
    system bin/"kcc", "hi.c", "-o", "hi-kcc"
    system "./hi-kcc"
  end
end
'''


def scoop(version, host):
    archs = {"64bit": "x86_64", "32bit": "i686", "arm64": "aarch64"}
    now, later = {}, {}
    for arch, cpu in archs.items():
        triple = f"{cpu}-windows-gnu"
        _, url, digest = host(triple)
        now[arch] = {"url": url, "hash": digest, "extract_dir": f"kairo-{version}-{triple}"}
        later[arch] = {"url": url.replace(version, "$version"), "extract_dir": f"kairo-$version-{triple}"}
    return json.dumps({
        "version": version,
        "description": DESC,
        "homepage": HOME,
        "license": {"identifier": LICENSE, "url": f"{REPO}/blob/main/LICENSE"},
        "architecture": now,
        "bin": [f"bin\\{tool}.exe" for tool in TOOLS],
        "checkver": {"github": REPO},
        "autoupdate": {"architecture": later, "hash": {"url": "$baseurl/SHA256SUMS"}},
    }, indent=4) + "\n"


def nix(version, host):
    rows = []
    for system, triple in (("x86_64-linux", "x86_64-linux-musl"), ("aarch64-linux", "aarch64-linux-musl"),
                           # nixpkgs dropped x86_64-darwin in 26.11.
                           ("aarch64-darwin", "arm64-apple-macosx11.0")):
        _, url, digest = host(triple)
        rows.append(f'        {system} = {{\n          url = "{url}";\n          sha256 = "{digest}";\n        }};')
    hosts = "\n".join(rows)
    return f'''{{
  description = "{DESC}";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    {{ nixpkgs, ... }}:
    let
      version = "{version}";
      hosts = {{
{hosts}
      }};
    in
    {{
      packages = nixpkgs.lib.mapAttrs (
        system: archive:
        let
          pkgs = nixpkgs.legacyPackages.${{system}};
        in
        rec {{
          default = kairo;
          kairo = pkgs.stdenvNoCC.mkDerivation {{
            pname = "kairo";
            inherit version;
            src = pkgs.fetchurl archive;
            nativeBuildInputs = [ pkgs.unzip ];
            dontConfigure = true;
            dontBuild = true;
            # The tools are self-contained and the sysroots belong to other systems: patch neither.
            dontFixup = true;
            dontUpdateAutotoolsGnuConfigScripts = true;
            installPhase = \'\'
              mkdir -p $out/bin $out/lib
              cp -R . $out/lib/kairo
              for tool in {" ".join(UNIX_TOOLS)}; do
                ln -s ../lib/kairo/bin/$tool $out/bin/$tool
              done
            \'\';
            meta = {{
              description = "{DESC}";
              homepage = "{HOME}";
              license = nixpkgs.lib.licenses.asl20;
              mainProgram = "kairo";
              platforms = builtins.attrNames hosts;
              sourceProvenance = [ nixpkgs.lib.sourceTypes.binaryNativeCode ];
            }};
          }};
        }}
      ) hosts;
    }};
}}
'''


# path in a repository: (commit tag, its text). Each repository holds exactly one of these.
FILES = {
    "Formula/kairo.rb": ("Formula", homebrew),
    "bucket/kairo.json": ("Bucket", scoop),
    "flake.nix": ("Nix", nix),
}


def fetch(url):
    headers = {"User-Agent": "kairo-update"}
    # API only: asset downloads redirect to another host, which must not get the token
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as reply:
        return reply.read()


def number(version):
    return tuple(map(int, version.split(".")))


def main(root):
    found = [path for path in FILES if (root / path).is_file()]
    if len(found) != 1:
        sys.exit(f"expected one of {', '.join(FILES)} here, found {len(found)}")
    path = found[0]
    kind, text = FILES[path]
    current = re.search(r"/releases/download/v(\d+\.\d+\.\d+)/", (root / path).read_text())
    if not current:
        sys.exit(f"{path} names no Kairo release")
    current = current[1]

    release = json.loads(fetch(API))
    tag = release["tag_name"]
    if release["draft"] or release["prerelease"]:
        sys.exit(f"{tag} is a draft or a prerelease")
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        sys.exit(f"{tag} is not a version tag")
    version = tag[1:]
    if number(version) < number(current):
        sys.exit(f"the newest release is {tag}, older than {current} in {path}")
    if version == current:
        print(f"{path} is at {version}: nothing to do")
        return

    assets = {asset["name"]: asset for asset in release["assets"]}
    if "SHA256SUMS" not in assets:
        sys.exit(f"{tag} has no SHA256SUMS")
    sums = fetch(assets["SHA256SUMS"]["browser_download_url"])
    sha = read_sums(sums.decode())
    for name, digest in [("SHA256SUMS", hashlib.sha256(sums).hexdigest()), *sha.items()]:
        if name not in assets:
            sys.exit(f"{tag} has no asset {name}")
        if assets[name].get("digest") != f"sha256:{digest}":
            sys.exit(f"{name}: the checksum differs from GitHub's digest of the asset")

    # the text is complete before the file is opened: a missing archive leaves it untouched
    (root / path).write_text(text(version, hosts(version, sha, f"the SHA256SUMS of {tag}")))
    message = f"[{kind}] kairo {version}"
    print(message)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write(f"message={message}\n")


if __name__ == "__main__":
    main(Path(__file__).resolve().parent)
