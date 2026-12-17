#!/usr/bin/env python3
"""Ragnarok Mod Manager - Aviso a Discord con el resultado del scanner.

Lo llama el workflow .github/workflows/mod_scanner.yml despues de scan_mods.py.
Lee /tmp/scan_report.json (lo escribe scan_mods.py) y manda un embed.
"""

import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPORT_FILE = '/tmp/scan_report.json' if os.path.isdir('/tmp') else os.path.join(tempfile.gettempdir(), 'scan_report.json')
REPORT_PATHS = [REPORT_FILE, os.path.join(SCRIPT_DIR, '.tmp_scan_report.json')]
EMPTY_REPORT = {'total': 0, 'unknown_both': 0, 'client': 0, 'server': 0, 'mods': []}


def load_report():
    for path in REPORT_PATHS:
        try:
            with open(path, encoding='utf-8') as f:
                report = json.load(f)
            print('Report leido de {}'.format(path))
            return report
        except (OSError, ValueError):
            continue
    print('Sin reporte del scanner, se usa un reporte vacio')
    return EMPTY_REPORT


def build_payload(report):
    embed = {
        'title': '\U0001F4E6 Scanner de Mods Finalizado',
        'description': 'Se procesaron {} nuevos mods.'.format(report.get('total', 0)),
        'color': 3066993,
        'fields': [
            {'name': '\U0001F3D7\uFE0F Server-Side', 'value': '{} mods'.format(report.get('server', 0)), 'inline': True},
            {'name': '\U0001F4BB Client-Side', 'value': '{} mods'.format(report.get('client', 0)), 'inline': True},
            {'name': '\U0001F504 Server+Client', 'value': '{} mods'.format(report.get('unknown_both', 0)), 'inline': True},
        ],
        'footer': {'text': 'Ragnarok Mod Manager \u2022 {}'.format(datetime.now().strftime('%Y-%m-%d %H:%M'))},
        'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    }

    mods = report.get('mods') or []
    if mods:
        lines = ['`{}` ({})'.format(m['name'], m['side']) for m in mods[:15]]
        if len(mods) > 15:
            lines.append('... y {} mas'.format(len(mods) - 15))
        embed['fields'].append({'name': '\U0001F195 Nuevos', 'value': '\n'.join(lines)[:1024], 'inline': False})

    return {'embeds': [embed]}


def main():
    webhook = os.environ.get('DISCORD_WEBHOOK', '').strip()
    if not webhook:
        print('ERROR: falta la variable DISCORD_WEBHOOK')
        return 1

    payload = build_payload(load_report())
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(webhook, data=data, method='POST')
    req.add_header('Content-Type', 'application/json')
    req.add_header('User-Agent', 'RagnarokModManager (https://github.com/betterivoup/ragnarok-actualizaciones, 1.0)')

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print('Discord notification sent: HTTP {}'.format(resp.status))
            return 0
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')[:500]
        print('Discord rechazo el aviso: HTTP {} {}'.format(e.code, body))
    except Exception as e:  # red caida, DNS, timeout
        print('Error enviando el aviso a Discord: {}: {}'.format(type(e).__name__, e))

    # El scanner ya hizo su trabajo: no rompemos el job por un aviso fallido.
    return 0


if __name__ == '__main__':
    sys.exit(main())
