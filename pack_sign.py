#!/usr/bin/env python3
"""Firma RSA-SHA256 (PKCS#1 v1.5) para pack.json usando solo la libreria estandar.

Compatible con la verificacion del launcher (Pack.cs):
  RSACryptoServiceProvider.VerifyData(bytes, "SHA256", sig)
La clave privada es el XML .NET (RSAPrivateKey) que se guarda como secreto
en GitHub Actions; nunca se sube al repo.
"""

import base64
import hashlib
import xml.etree.ElementTree as ET

_SHA256_DIGEST_INFO = bytes.fromhex('3031300d060960864801650304020105000420')


def _b64int(node, name):
    value = node.findtext(name)
    if not value:
        raise ValueError('Falta el campo {} en la clave privada XML'.format(name))
    return int.from_bytes(base64.b64decode(value.strip()), 'big')


def load_private_xml(xml_text):
    root = ET.fromstring(xml_text)
    modulus = _b64int(root, 'Modulus')
    private_exp = _b64int(root, 'D')
    if modulus <= 0 or private_exp <= 0:
        raise ValueError('Clave privada XML invalida')
    return modulus, private_exp


def sign_sha256(data, xml_text):
    modulus, private_exp = load_private_xml(xml_text)
    key_size = (modulus.bit_length() + 7) // 8
    digest = hashlib.sha256(data).digest()
    t = _SHA256_DIGEST_INFO + digest
    if key_size < len(t) + 11:
        raise ValueError('La clave RSA es demasiado chica')
    em = b'\x00\x01' + b'\xff' * (key_size - len(t) - 3) + b'\x00' + t
    signature = pow(int.from_bytes(em, 'big'), private_exp, modulus)
    return base64.b64encode(signature.to_bytes(key_size, 'big')).decode('ascii')


def verify_sha256(data, sig_b64, xml_text):
    root = ET.fromstring(xml_text)
    modulus = _b64int(root, 'Modulus')
    public_exp = _b64int(root, 'Exponent')
    key_size = (modulus.bit_length() + 7) // 8
    sig = int.from_bytes(base64.b64decode(sig_b64), 'big')
    em = pow(sig, public_exp, modulus).to_bytes(key_size, 'big')
    expected_tail = _SHA256_DIGEST_INFO + hashlib.sha256(data).digest()
    expected_prefix = b'\x00\x01' + b'\xff' * (key_size - len(expected_tail) - 3) + b'\x00'
    return em == expected_prefix + expected_tail
