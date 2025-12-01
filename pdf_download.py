#!/usr/bin/env python3
"""
pdf_download.py

Usage examples:
    # pair-style: url filename url filename ...
    python pdf_download.py "https://example.com/doc1.pdf" "mydoc1.pdf" \
                            "https://example.org/other.pdf" "notes.pdf"

    # from a mapping file (CSV or whitespace separated): each line -> url,filename
    python pdf_download.py --map mappings.txt
Options:
    --outdir DIR       save files into DIR (created if needed)
    --no-clobber       don't overwrite existing files
    --timeout N        HTTP timeout seconds (default 15)
    --quiet            reduce output (still prints errors)
"""

import argparse
import sys
import os
import requests
from requests.exceptions import RequestException
import shutil
import time

def is_pdf_signature(chunk: bytes) -> bool:
    return chunk.startswith(b'%PDF-')

def download_stream(url: str, dest_path: str, timeout: int = 15, no_clobber: bool = False, quiet: bool = False):
    if no_clobber and os.path.exists(dest_path):
        if not quiet:
            print(f"Skipping (exists): {dest_path}")
        return True

    try:
        with requests.get(url, stream=True, timeout=timeout, allow_redirects=True) as r:
            r.raise_for_status()

            content_type = r.headers.get('Content-Type', '').lower()
            content_length = r.headers.get('Content-Length')
            # Peek first bytes to check signature (requests stream yields raw bytes via iter_content)
            iter_bytes = r.iter_content(chunk_size=8192)
            first_chunk = b''
            try:
                first_chunk = next(iter_bytes)
            except StopIteration:
                print(f"Error: URL returned empty body: {url}")
                return False

            looks_like_pdf = (('application/pdf' in content_type) or is_pdf_signature(first_chunk))
            if not looks_like_pdf:
                # still offer to save, but warn
                print(f"Warning: response for {url} does not look like a PDF (Content-Type: {content_type}). Will still save and you can inspect it.")

            # write first chunk + rest
            os.makedirs(os.path.dirname(dest_path) or '.', exist_ok=True)
            tmp_path = dest_path + '.part'
            total_written = 0
            start = time.time()
            with open(tmp_path, 'wb') as f:
                f.write(first_chunk)
                total_written += len(first_chunk)
                # simple progress output
                if content_length and not quiet:
                    try:
                        total_size = int(content_length)
                    except ValueError:
                        total_size = None
                else:
                    total_size = None

                if not quiet:
                    if total_size:
                        print(f"Downloading {dest_path} ({total_size} bytes)...")
                    else:
                        print(f"Downloading {dest_path} (size unknown)...")

                for chunk in iter_bytes:
                    if chunk:
                        f.write(chunk)
                        total_written += len(chunk)
                        if not quiet and total_size:
                            pct = total_written / total_size * 100
                            # simple one-line progress
                            print(f"\r  {total_written}/{total_size} bytes ({pct:5.1f}%)", end='', flush=True)

            if not quiet and total_size:
                print()  # newline after progress

            # final sanity check: first bytes PDF?
            with open(tmp_path, 'rb') as fcheck:
                header = fcheck.read(5)
                if not is_pdf_signature(header):
                    print(f"Warning: downloaded file '{dest_path}' does not start with %PDF- header. It might not be a valid PDF.")

            # move tmp to final
            shutil.move(tmp_path, dest_path)
            elapsed = time.time() - start
            if not quiet:
                print(f"Saved {dest_path} ({total_written} bytes) in {elapsed:.1f}s")

            return True
    except RequestException as e:
        print(f"Error downloading {url}: {e}")
        return False
    except KeyboardInterrupt:
        print("Interrupted by user")
        return False

def parse_map_file(path):
    pairs = []
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            # allow csv or whitespace splitting
            if ',' in line:
                parts = [p.strip() for p in line.split(',', 1)]
            else:
                parts = line.split(None, 1)
            if len(parts) != 2:
                raise ValueError(f"Bad mapping line (expected 'url,filename'): {line}")
            pairs.append((parts[0], parts[1]))
    return pairs

def main():
    parser = argparse.ArgumentParser(description="Download PDFs from URLs and save with custom names.")
    parser.add_argument('pairs', nargs='*', help='Pairs: url filename url filename ...')
    parser.add_argument('--map', help='Path to mapping file (each line: url,filename or url filename)', default=None)
    parser.add_argument('--outdir', help='Directory to save files', default='.')
    parser.add_argument('--no-clobber', help="Don't overwrite existing files", action='store_true')
    parser.add_argument('--timeout', type=int, default=15, help='HTTP timeout seconds')
    parser.add_argument('--quiet', help='Suppress progress output', action='store_true')
    args = parser.parse_args()

    pairs = []
    if args.map:
        pairs.extend(parse_map_file(args.map))

    if args.pairs:
        if len(args.pairs) % 2 != 0:
            print("Error: when supplying pairs on command line you must give an even number of arguments: url filename url filename ...")
            sys.exit(2)
        it = iter(args.pairs)
        for u, fn in zip(it, it):
            pairs.append((u, fn))

    if not pairs:
        parser.print_help()
        sys.exit(1)

    # ensure outdir exists
    os.makedirs(args.outdir, exist_ok=True)

    success_count = 0
    for url, filename in pairs:
        # sanitize filename and form full path
        safe_name = os.path.basename(filename)
        dest = os.path.join(args.outdir, safe_name)
        ok = download_stream(url, dest, timeout=args.timeout, no_clobber=args.no_clobber, quiet=args.quiet)
        if ok:
            success_count += 1

    print(f"\nDone. {success_count}/{len(pairs)} downloads succeeded.")

if __name__ == '__main__':
    main()
