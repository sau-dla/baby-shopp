#!/usr/bin/env python3
"""Servidor local ligero para Baby Shopp con persistencia de catálogo, categorías y fotos."""

import base64
import json
import os
import re
import secrets
import threading
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DATA_FILE = os.path.join(DATA_DIR, "catalogo.json")
SEED_FILE = os.path.join(DATA_DIR, "catalogo.seed.json")
SESSIONS_FILE = os.path.join(DATA_DIR, "sessions.json")
PRODUCTOS_DIR = os.path.join(BASE_DIR, "productos")
DATA_LOCK = threading.Lock()

# Administradores locales opcionales vía variable de entorno BABY_SHOPP_ADMIN_USERS (JSON)
# En producción la autenticación se gestiona directamente con Supabase Auth.
def _load_local_admins():
    raw = os.environ.get("BABY_SHOPP_ADMIN_USERS", "").strip()
    if not raw:
        return ()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return tuple(
                {"usuario": str(item["usuario"]), "contrasena": str(item["contrasena"])}
                for item in parsed
                if isinstance(item, dict) and item.get("usuario") and item.get("contrasena")
            )
    except Exception:
        pass
    return ()


ADMIN_USERS = _load_local_admins()

VALID_BADGES = {
    "badge-sky",
    "badge-butter",
    "badge-mint",
    "badge-blush",
    "badge-lavender",
    "badge-peach",
}

DEFAULT_DATA = {
    "categorias": [
        {"nombre": "Conjuntos", "badgeClass": "badge-sky"},
        {"nombre": "Bodies", "badgeClass": "badge-butter"},
        {"nombre": "Pijamitas", "badgeClass": "badge-mint"},
        {"nombre": "Accesorios", "badgeClass": "badge-blush"},
    ],
    "tallas": [],
    "productos": [
        {
            "id": 1,
            "nombre": "Conjunto Nube Algodón (2 piezas)",
            "categoria": "Conjuntos",
            "badgeClass": "badge-sky",
            "genero": "Niño",
            "precio": 24,
            "tallas": "0–3m · 3–6m · 6–12m",
            "listaTallas": ["0–3m", "3–6m", "6–12m"],
            "material": "100 % Algodón orgánico peinado",
            "cuidado": "Lavado suave en agua fría",
            "descripcion": "Suéter liviano celeste bebé con nube bordada y pantalón crema a juego con botones de madera natural.",
            "imagen": "productos/prod_1.jpg",
            "galeria": ["productos/prod_1.jpg", "productos/prod_1_b.jpg", "productos/prod_1_c.jpg"],
        },
        {
            "id": 2,
            "nombre": "Body Osito Mantequilla",
            "categoria": "Bodies",
            "badgeClass": "badge-butter",
            "genero": "Unisex",
            "precio": 16,
            "tallas": "RN · 0–3m · 3–9m",
            "listaTallas": ["RN", "0–3m", "3–9m"],
            "material": "Algodón hipoalergénico extrasuave",
            "cuidado": "Broches suaves sin níquel",
            "descripcion": "Body en tono amarillo mantequilla pastel con delicado bordado de osito y broches cómodos para el cambio diario.",
            "imagen": "productos/prod_2.jpg",
            "galeria": ["productos/prod_2.jpg", "productos/prod_2_b.jpg", "productos/prod_2_c.jpg"],
        },
        {
            "id": 3,
            "nombre": "Pijamita Dulces Sueños Menta",
            "categoria": "Pijamitas",
            "badgeClass": "badge-mint",
            "genero": "Unisex",
            "precio": 22,
            "tallas": "3–6m · 6–12m · 12–18m",
            "listaTallas": ["3–6m", "6–12m", "12–18m"],
            "material": "Algodón respirable de punto suave",
            "cuidado": "Costuras planas antirozaduras",
            "descripcion": "Enterito con piecitos en verde menta suave con estrellitas crema, ideal para noches cálidas y cómodas.",
            "imagen": "productos/prod_3.jpg",
            "galeria": ["productos/prod_3.jpg", "productos/prod_3_b.jpg", "productos/prod_3_c.jpg"],
        },
        {
            "id": 4,
            "nombre": "Set Recién Nacido Rosa Pastel",
            "categoria": "Accesorios",
            "badgeClass": "badge-blush",
            "genero": "Niña",
            "precio": 28,
            "tallas": "0–3m · 3–6m",
            "listaTallas": ["0–3m", "3–6m"],
            "material": "Tejido suave y muselina orgánica",
            "cuidado": "Presentación ideal para regalo",
            "descripcion": "Delicado set de 3 piezas con zapatitos tejidos en rosa empolvado, babero festoneado y mantita de muselina crema.",
            "imagen": "productos/prod_4.jpg",
            "galeria": ["productos/prod_4.jpg", "productos/prod_4_b.jpg", "productos/prod_4_c.jpg"],
        },
    ],
}


def ensure_data_file():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(PRODUCTOS_DIR, exist_ok=True)
    if not os.path.exists(DATA_FILE):
        initial_data = DEFAULT_DATA
        if os.path.exists(SEED_FILE):
            try:
                with open(SEED_FILE, "r", encoding="utf-8") as sf:
                    loaded_seed = json.load(sf)
                if isinstance(loaded_seed, dict):
                    initial_data = loaded_seed
            except Exception:
                initial_data = DEFAULT_DATA
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(initial_data, f, ensure_ascii=False, indent=2)


def load_data():
    ensure_data_file()
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "categorias" not in data:
        data["categorias"] = list(DEFAULT_DATA["categorias"])
    if "tallas" not in data:
        data["tallas"] = []
    if "productos" not in data:
        data["productos"] = list(DEFAULT_DATA["productos"])
    return data


def save_data(data):
    ensure_data_file()
    tmp_path = DATA_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, DATA_FILE)


def load_sessions():
    ensure_data_file()
    if not os.path.exists(SESSIONS_FILE):
        return {}
    try:
        with open(SESSIONS_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
            return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def save_sessions(sessions):
    ensure_data_file()
    tmp_path = SESSIONS_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(sessions, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, SESSIONS_FILE)


def verify_admin_credentials(usuario, contrasena):
    u_clean = str(usuario or "").strip().lower()
    p_clean = str(contrasena or "")
    for acc in ADMIN_USERS:
        if acc["usuario"].lower() == u_clean and acc["contrasena"] == p_clean:
            return acc["usuario"]
    return None


def save_data_url_image(data_url):
    """Guarda un data:image/...;base64,... en productos/ y retorna su ruta relativa."""
    m = re.match(r"^data:image/(jpeg|jpg|png|webp|gif);base64,(.+)$", data_url, re.S | re.I)
    if not m:
        return None
    ext = m.group(1).lower()
    if ext == "jpeg":
        ext = "jpg"
    raw = base64.b64decode(m.group(2))
    fname = f"upload_{uuid.uuid4().hex[:12]}.{ext}"
    abs_path = os.path.join(PRODUCTOS_DIR, fname)
    with open(abs_path, "wb") as f:
        f.write(raw)
    return f"productos/{fname}"


def normalize_gallery(galeria):
    saved = []
    for item in galeria or []:
        if not isinstance(item, str) or not item.strip():
            continue
        item = item.strip()
        if item.startswith("data:image/"):
            rel = save_data_url_image(item)
            if rel:
                saved.append(rel)
        elif item.startswith("productos/") and ".." not in item:
            saved.append(item)
    return saved


def cleanup_orphan_uploads(data):
    """Elimina únicamente archivos upload_*.ext en productos/ que ya no usa ningún producto."""
    used = set()
    for p in data.get("productos", []):
        if p.get("imagen"):
            used.add(p["imagen"])
        for g in p.get("galeria", []):
            used.add(g)
    try:
        for fname in os.listdir(PRODUCTOS_DIR):
            if not fname.startswith("upload_"):
                continue
            rel = f"productos/{fname}"
            if rel not in used:
                try:
                    os.remove(os.path.join(PRODUCTOS_DIR, fname))
                except OSError:
                    pass
    except OSError:
        pass


class BabyShoppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def end_headers(self):
        # Evitar caché vieja en API y habilitar CORS/PNA para file:// y teléfono
        if self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Admin-Token")
            self.send_header("Access-Control-Allow-Private-Network", "true")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def get_admin_user(self):
        token = (self.headers.get("X-Admin-Token") or "").strip()
        if not token:
            return None
        with DATA_LOCK:
            sessions = load_sessions()
            user = sessions.get(token)
        if not user:
            return None
        allowed = {a["usuario"].lower() for a in ADMIN_USERS}
        return user if str(user).lower() in allowed else None

    def require_admin(self):
        user = self.get_admin_user()
        if not user:
            self.send_json(
                {"error": "Solo los administradores autorizados pueden modificar el catálogo."},
                401,
            )
            return None
        return user

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 35 * 1024 * 1024:
            return None
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        # Bloquear acceso directo a archivos internos de datos/sesiones
        if parsed.path.startswith("/data/"):
            self.send_json({"error": "Acceso denegado"}, 403)
            return
        if parsed.path == "/api/catalogo":
            with DATA_LOCK:
                data = load_data()
            self.send_json(data, 200)
            return
        if parsed.path == "/api/me":
            user = self.get_admin_user()
            self.send_json({"authenticated": bool(user), "usuario": user}, 200)
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/logout":
            token = (self.headers.get("X-Admin-Token") or "").strip()
            if token:
                with DATA_LOCK:
                    sessions = load_sessions()
                    if token in sessions:
                        del sessions[token]
                        save_sessions(sessions)
            self.send_json({"ok": True}, 200)
            return

        try:
            body = self.read_json_body()
            if body is None:
                self.send_json({"error": "Cuerpo JSON vacío o demasiado grande"}, 400)
                return
        except Exception as exc:
            self.send_json({"error": f"JSON inválido: {exc}"}, 400)
            return

        if parsed.path == "/api/login":
            user = verify_admin_credentials(body.get("usuario"), body.get("contrasena"))
            if not user:
                self.send_json({"error": "Usuario o contraseña incorrectos."}, 401)
                return
            token = secrets.token_urlsafe(32)
            with DATA_LOCK:
                sessions = load_sessions()
                sessions[token] = user
                save_sessions(sessions)
            self.send_json({"token": token, "usuario": user}, 200)
            return

        # Todos los endpoints de escritura requieren uno de los 2 administradores
        if not self.require_admin():
            return

        if parsed.path == "/api/tallas":
            raw = body.get("tallas")
            if isinstance(raw, list):
                names = [str(x).strip() for x in raw if str(x).strip()]
            else:
                single = str(body.get("nombre", "")).strip()
                names = [x.strip() for x in re.split(r"[,/·;]+", single) if x.strip()]
            if not names:
                self.send_json({"error": "Escribe al menos una talla válida"}, 400)
                return
            with DATA_LOCK:
                data = load_data()
                existing_lower = {t.lower() for t in data["tallas"]}
                for name in names:
                    if len(name) <= 24 and name.lower() not in existing_lower:
                        data["tallas"].append(name)
                        existing_lower.add(name.lower())
                save_data(data)
            self.send_json(data, 200)
            return

        if parsed.path == "/api/categorias":
            nombre = str(body.get("nombre", "")).strip()
            badge = str(body.get("badgeClass", "badge-sky")).strip()
            if not nombre or len(nombre) > 40:
                self.send_json({"error": "Nombre de categoría inválido"}, 400)
                return
            if badge not in VALID_BADGES:
                badge = "badge-sky"
            with DATA_LOCK:
                data = load_data()
                existing = next(
                    (c for c in data["categorias"] if c["nombre"].lower() == nombre.lower()),
                    None,
                )
                if existing:
                    existing["badgeClass"] = badge
                else:
                    data["categorias"].append({"nombre": nombre, "badgeClass": badge})
                save_data(data)
            self.send_json(data, 200)
            return

        if parsed.path == "/api/productos":
            nombre = str(body.get("nombre", "")).strip()
            categoria = str(body.get("categoria", "")).strip()
            genero = str(body.get("genero", "Unisex")).strip()
            if genero not in ("Niña", "Niño", "Unisex"):
                genero = "Unisex"
            try:
                precio = float(body.get("precio", 0))
            except (TypeError, ValueError):
                precio = -1
            if not nombre or not categoria or precio < 0:
                self.send_json({"error": "Nombre, categoría y precio válido son obligatorios"}, 400)
                return
            # Redondear limpio: entero si no tiene decimales
            precio_val = int(precio) if precio.is_integer() else round(precio, 2)

            lista_tallas = [
                str(t).strip()
                for t in (body.get("listaTallas") or [])
                if str(t).strip()
            ]
            if not lista_tallas:
                lista_tallas = ["Única"]
            tallas_str = " · ".join(lista_tallas)

            material = str(body.get("material", "")).strip()
            cuidado = str(body.get("cuidado", "")).strip()
            descripcion = str(body.get("descripcion", "")).strip()

            galeria = normalize_gallery(body.get("galeria"))
            if not galeria:
                self.send_json({"error": "Agrega al menos una foto para la prenda"}, 400)
                return

            main_idx = body.get("mainIndex", 0)
            try:
                main_idx = int(main_idx)
            except (TypeError, ValueError):
                main_idx = 0
            if 0 <= main_idx < len(galeria) and main_idx != 0:
                galeria.insert(0, galeria.pop(main_idx))

            with DATA_LOCK:
                data = load_data()
                cat_obj = next(
                    (c for c in data["categorias"] if c["nombre"].lower() == categoria.lower()),
                    None,
                )
                if cat_obj:
                    categoria = cat_obj["nombre"]
                    badge_class = cat_obj["badgeClass"]
                else:
                    badge_class = str(body.get("badgeClass", "badge-sky")).strip()
                    if badge_class not in VALID_BADGES:
                        badge_class = "badge-sky"
                    data["categorias"].append({"nombre": categoria, "badgeClass": badge_class})

                prod_id = body.get("id")
                updated = None
                if prod_id is not None:
                    for idx, existing in enumerate(data["productos"]):
                        if str(existing.get("id")) == str(prod_id):
                            updated = {
                                "id": existing["id"],
                                "nombre": nombre,
                                "categoria": categoria,
                                "badgeClass": badge_class,
                                "genero": genero,
                                "precio": precio_val,
                                "tallas": tallas_str,
                                "listaTallas": lista_tallas,
                                "material": material,
                                "cuidado": cuidado,
                                "descripcion": descripcion,
                                "imagen": galeria[0],
                                "galeria": galeria,
                            }
                            data["productos"][idx] = updated
                            break

                if updated is None:
                    max_id = max((int(p.get("id", 0)) for p in data["productos"]), default=0)
                    updated = {
                        "id": max_id + 1,
                        "nombre": nombre,
                        "categoria": categoria,
                        "badgeClass": badge_class,
                        "genero": genero,
                        "precio": precio_val,
                        "tallas": tallas_str,
                        "listaTallas": lista_tallas,
                        "material": material,
                        "cuidado": cuidado,
                        "descripcion": descripcion,
                        "imagen": galeria[0],
                        "galeria": galeria,
                    }
                    # Colocar la mercancía nueva al principio para verla de inmediato
                    data["productos"].insert(0, updated)

                save_data(data)
                cleanup_orphan_uploads(data)
            self.send_json({"producto": updated, "catalogo": data}, 200)
            return

        self.send_json({"error": "Endpoint no encontrado"}, 404)

    def do_DELETE(self):
        if not self.require_admin():
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/productos/"):
            prod_id = unquote(parsed.path[len("/api/productos/"):]).strip()
            with DATA_LOCK:
                data = load_data()
                before = len(data["productos"])
                data["productos"] = [p for p in data["productos"] if str(p.get("id")) != prod_id]
                if len(data["productos"]) == before:
                    self.send_json({"error": "Producto no encontrado"}, 404)
                    return
                save_data(data)
                cleanup_orphan_uploads(data)
            self.send_json(data, 200)
            return

        if parsed.path.startswith("/api/tallas/"):
            size_name = unquote(parsed.path[len("/api/tallas/"):]).strip()
            with DATA_LOCK:
                data = load_data()
                data["tallas"] = [t for t in data["tallas"] if t.lower() != size_name.lower()]
                save_data(data)
            self.send_json(data, 200)
            return

        if parsed.path.startswith("/api/categorias/"):
            cat_name = unquote(parsed.path[len("/api/categorias/"):]).strip()
            with DATA_LOCK:
                data = load_data()
                data["categorias"] = [
                    c for c in data["categorias"] if c["nombre"].lower() != cat_name.lower()
                ]
                for p in data["productos"]:
                    if p.get("categoria", "").lower() == cat_name.lower():
                        p["categoria"] = "General"
                        p["badgeClass"] = "badge-butter"
                save_data(data)
            self.send_json(data, 200)
            return

        self.send_json({"error": "Endpoint no encontrado"}, 404)


def main():
    ensure_data_file()
    port = int(os.environ.get("PORT", "8088"))
    server = ThreadingHTTPServer(("0.0.0.0", port), BabyShoppHandler)
    print(f"Baby Shopp server activo en http://0.0.0.0:{port}/ (datos en {DATA_FILE})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

