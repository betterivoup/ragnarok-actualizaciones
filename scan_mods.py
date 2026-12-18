#!/usr/bin/env python3
"""Ragnarok Mod Manager Scanner - Detecta y clasifica mods nuevos"""

import json, base64, hashlib, os, re, subprocess, sys, tempfile, zipfile
from datetime import datetime
import pack_sign

# directorio donde corra el script (para rutas relativas)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(SCRIPT_DIR)
TMP_REPORT = os.path.join(SCRIPT_DIR, '.tmp_scan_report.json')

def load_classification():
    with open('mod_manager/side_classification.json') as f:
        return json.load(f)

def side_from_toml(jar_path):
    """Lee el side declarado en el mods.toml del jar (NeoForge/Forge).

    Los mods de Ragnarok declaran side="CLIENT"|"SERVER"|"BOTH" en el bloque
    [[dependencies.<su propio modId>]]. Devuelve 'client', 'server', 'both' o
    None si el jar no trae mods.toml o no declara side.
    """
    try:
        with zipfile.ZipFile(jar_path) as z:
            toml_names = [n for n in z.namelist() if n.endswith('mods.toml')]
            if not toml_names:
                return None
            text = z.read(toml_names[0]).decode('utf-8', 'replace')
    except (OSError, zipfile.BadZipFile):
        return None

    # modId propio: primer [[mods]] del archivo
    m = re.search(r'\[\[mods\]\](.*?)(?=\n\[|\Z)', text, re.S)
    if not m:
        return None
    mid = re.search(r'modId\s*=\s*"([^"]+)"', m.group(1))
    if not mid:
        return None
    mod_id = mid.group(1)

    # bloque [[dependencies.<mod_id>]] de su propio mod
    dep = re.search(
        r'\[\[dependencies\.' + re.escape(mod_id) + r'\]\](.*?)(?=\n\[|\Z)',
        text, re.S)
    if not dep:
        return None
    side = re.search(r'side\s*=\s*"([^"]+)"', dep.group(1))
    if not side:
        return None
    value = side.group(1).strip().upper()
    if value == 'CLIENT':
        return 'client'
    if value == 'SERVER':
        return 'server'
    if value == 'BOTH':
        return 'both'
    return None


def classify_mod(jar_name, classification, jar_path=None):
    # 1) el mods.toml del propio jar es la fuente mas confiable
    if jar_path:
        side = side_from_toml(jar_path)
        if side:
            return side
    # 2) la clasificacion manual
    side = classification.get(jar_name)
    if side is None:
        lower = jar_name.lower()
        if '-server-' in lower:
            side = 'server'
        elif '-client-' in lower or lower.startswith('client-'):
            side = 'client'
        elif '-common-' in lower:
            side = 'both'
        else:
            side = 'both'
    return side


def main():
    classification = load_classification()
    
    # Obtener todos los .jar en la carpeta mods/
    mods_dir = 'mods'
    if not os.path.exists(mods_dir):
        os.makedirs(mods_dir, exist_ok=True)
    
    jar_files = sorted([f for f in os.listdir(mods_dir) if f.endswith('.jar')])
    print(f'Found {len(jar_files)} .jar files in mods/')
    
    # Leer pack.json actual
    with open('pack.json', 'rb') as f:
        pack = json.loads(f.read())
    data_b64 = pack['data']
    raw = base64.b64decode(data_b64)
    rows = json.loads(raw)
    existing_paths = {r['path'] for r in rows}
    
    new_mods = []
    for jar_name in jar_files:
        jar_path = f'mods/{jar_name}'
        
        if jar_path in existing_paths:
            print(f'  \u27f9 {jar_name} - ya existe en pack, skipping')
            continue
        
        jar_full_path = os.path.join(mods_dir, jar_name)
        
        # Determinar side (mods.toml del jar primero, luego clasificacion manual)
        side = classify_mod(jar_name, classification, jar_full_path)
        
        # Calcular hash
        file_hash = ''
        if os.path.exists(jar_full_path):
            with open(jar_full_path, 'rb') as f:
                file_hash = hashlib.sha256(f.read()).hexdigest()
        
        # URL del mod
        mod_url = 'https://raw.githubusercontent.com/betterivoup/ragnarok-actualizaciones/main/mods/{}'.format(jar_name)
        
        entry = {
            'path': jar_path,
            'hash': file_hash,
            'url': mod_url,
            'side': side
        }
        
        new_mods.append({
            'name': jar_name,
            'side': side,
            'entry': entry,
            'hash': file_hash
        })
        
        print('  \u27f9 {} - side: {} - hash: {}'.format(jar_name, side, file_hash[:16] if file_hash else 'N/A'))
    
    if not new_mods:
        print('Ning\u00fan nuevo mod para agregar.')
        # Guardar reporte vacío
        report = {'total': 0, 'unknown_both': 0, 'client': 0, 'server': 0, 'mods': []}
        with open(TMP_REPORT, 'w') as f:
            json.dump(report, f)
        return
    
    # Agregar nuevos mods al pack
    for mod in new_mods:
        rows.append(mod['entry'])
    print('\nTotal nuevos mods a agregar: {}'.format(len(new_mods)))
    
    # Re-ordenar rows por path
    rows.sort(key=lambda r: r['path'])
    
    # Crear nuevo data JSON
    new_data = json.dumps(rows, separators=(',', ':'))
    b64_data = base64.b64encode(new_data.encode()).decode()

    # Firmar el nuevo pack. Sin clave privada NO se escribe: un pack con la
    # firma vieja rompe la actualizacion en todos los launchers.
    private_xml = os.environ.get('PACK_PRIVATE_KEY', '')
    key_file = os.environ.get('PACK_PRIVATE_KEY_FILE', '')
    if not private_xml and key_file and os.path.exists(key_file):
        with open(key_file, encoding='utf-8-sig') as kf:
            private_xml = kf.read()
    if not private_xml.strip():
        print('ERROR: falta PACK_PRIVATE_KEY (o PACK_PRIVATE_KEY_FILE); no se modifica pack.json')
        return 1
    signature = pack_sign.sign_sha256(new_data.encode(), private_xml)
    public_path = os.path.join(SCRIPT_DIR, 'publica.xml')
    if os.path.exists(public_path):
        with open(public_path, encoding='utf-8-sig') as pf:
            if not pack_sign.verify_sha256(new_data.encode(), signature, pf.read()):
                print('ERROR: la firma generada no valida con publica.xml; no se modifica pack.json')
                return 1

    # Actualizar pack.json
    new_pack = {
        'data': b64_data,
        'sig': signature
    }
    with open('pack.json', 'w', encoding='utf-8') as f:
        json.dump(new_pack, f, separators=(',', ':'))
    print('pack.json actualizado y firmado')
    
    # Actualizar cliente.txt (solo mods client-sided y both)
    cliente_path = 'cliente.txt'
    if os.path.exists(cliente_path):
        with open(cliente_path, 'r', encoding='utf-8') as cf:
            cliente_lines = cf.read().splitlines()
    else:
        cliente_lines = []
    for mod in new_mods:
        side = mod['side']
        name = mod['name']
        if side in ['both', 'client'] and name not in cliente_lines:
            cliente_lines.append(name)
    with open(cliente_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(cliente_lines) + '\n')
    
    # Actualizar solo-servidor.txt (solo mods server-sided y both)
    solo_path = 'solo-servidor.txt'
    if os.path.exists(solo_path):
        with open(solo_path, 'r', encoding='utf-8') as sf:
            solo_lines = sf.read().splitlines()
    else:
        solo_lines = []
    for mod in new_mods:
        side = mod['side']
        name = mod['name']
        if side in ['both', 'server'] and name not in solo_lines:
            solo_lines.append(name)
    with open('solo-servidor.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(solo_lines) + '\n')
    
    # Actualizar lista.json
    lista_path = 'lista.json'
    with open(lista_path, 'w', encoding='utf-8') as f:
        f.write(json.dumps(rows, separators=(',', ':')))
    print('lista.json actualizada')
    
    # Commit y push
    git_user = os.environ.get('GIT_USER', 'betterivoup-bot')
    git_email = os.environ.get('GIT_EMAIL', 'bot@ragnarok.dev')
    
    subprocess.run(['git', 'config', 'user.name', git_user], check=False)
    subprocess.run(['git', 'config', 'user.email', git_email], check=False)
    
    subprocess.run(['git', 'add', 'pack.json'],
                   capture_output=True, check=False)
    
    # Usar formato % en lugar de f-string para evitar problemas de comillas
    commit_msg = 'Mod Manager: Auto-add {} new mods [{}]'.format(len(new_mods), datetime.now().strftime('%Y-%m-%d %H:%M'))
    result = subprocess.run(['git', 'commit', '-m', commit_msg],
                            capture_output=True, text=True)
    print('Commit:', result.stdout)
    if result.stderr:
        print('Commit errors:', result.stderr)
    
    result_push = subprocess.run(['git', 'push'],
                                capture_output=True, text=True)
    print('Push output:', result_push.stdout)
    if result_push.stderr:
        print('Push errors:', result_push.stderr)
    
    # Preparar reporte para Discord
    unknown_mods = [m for m in new_mods if m['side'] in ['unknown', 'both']]
    client_mods = [m for m in new_mods if m['side'] == 'client']
    server_mods = [m for m in new_mods if m['side'] == 'server']
    
    report = {
        'total': len(new_mods),
        'unknown_both': len(unknown_mods),
        'client': len(client_mods),
        'server': len(server_mods),
        'mods': [{'name': m['name'], 'side': m['side']} for m in new_mods]
    }
    
    report_path = '/tmp/scan_report.json' if os.path.isdir('/tmp') else os.path.join(tempfile.gettempdir(), 'scan_report.json')
    with open(report_path, 'w') as f:
        json.dump(report, f)
    
    print('\nScanner completado. Report: {}'.format(report))
    return 0

if __name__ == '__main__':
    sys.exit(main() or 0)