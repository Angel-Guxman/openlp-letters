"""
OpenLP Song Importer
====================
Toma la letra de una canción como texto plano (una sola línea o multilínea),
la segmenta en slides y genera un archivo .xml compatible con OpenLP.

Uso:
    python openlp_song_importer.py --title "Glorioso" --author "Varios" --lines 4
    (el script pedirá la letra por stdin, o puedes pasarla con --lyrics "...")

API (para consumir desde un frontend):
    POST /import   body: { title, author, lyrics, lines_per_slide }
    La respuesta es el XML de OpenLP como string.
"""

import re
import uuid
import argparse
import sys
from xml.etree.ElementTree import Element, SubElement, tostring
from xml.dom import minidom

# ─────────────────────────────────────────────
#  1. NORMALIZAR TEXTO PLANO → LISTA DE LÍNEAS
# ─────────────────────────────────────────────

def normalize_lyrics(raw: str) -> list[str]:
    """
    Convierte texto plano (puede venir todo en una línea o con saltos)
    en una lista de líneas limpias, eliminando líneas vacías duplicadas.
    """
    # Si viene como una sola línea larga, intentamos detectar frases
    # usando mayúsculas como separador heurístico.
    if "\n" not in raw.strip():
        raw = split_single_line(raw)

    lines = raw.splitlines()
    result = []
    prev_empty = False
    for line in lines:
        line = line.strip()
        if not line:
            if not prev_empty and result:  # Máximo un salto de párrafo
                result.append("")
            prev_empty = True
        else:
            result.append(line)
            prev_empty = False

    # Quitar línea vacía al final
    while result and result[-1] == "":
        result.pop()

    return result


def split_single_line(text: str) -> str:
    """
    Heurística para partir una línea larga en varias líneas.
    
    Reglas de corte (en orden de prioridad):
    1. El token empieza con letra MAYÚSCULA (incluye letras acentuadas y ¡/¿)
    2. La línea acumulada tiene al menos 1 token
    3. El último token acumulado NO termina en coma, guión o paréntesis abierto
    4. El nuevo token NO es una continuación parentética (ej: empieza con "(")
    5. Si la línea actual ya tiene >=6 tokens, forzar corte en la siguiente mayúscula
    """
    tokens = [t for t in text.split(" ") if t]
    lines = []
    current = []

    def starts_uppercase(token: str) -> bool:
        # Quitar signos de inicio como ¡ ¿ ( antes de evaluar
        clean = token.lstrip("¡¿(")
        if not clean:
            return False
        return clean[0].isupper()

    def ends_continuation(token: str) -> bool:
        return bool(re.search(r"[,\-\(\[]$", token))

    for token in tokens:
        if not token:
            continue

        is_new_phrase = (
            current                          # hay contenido acumulado
            and starts_uppercase(token)      # empieza con mayúscula
            and not ends_continuation(current[-1])  # anterior no "arrastra"
            and not token.startswith("(")    # no es acotación
        )

        if is_new_phrase:
            lines.append(" ".join(current))
            current = [token]
        else:
            current.append(token)

    if current:
        lines.append(" ".join(current))

    return "\n".join(lines)


# ─────────────────────────────────────────────
#  2. SEGMENTAR LÍNEAS EN SLIDES
# ─────────────────────────────────────────────

def segment_into_slides(lines: list[str], lines_per_slide: int = 4) -> list[list[str]]:
    """
    Divide la lista de líneas en slides de `lines_per_slide` líneas.
    Respeta los párrafos (líneas vacías) como puntos de corte naturales.
    """
    # Primero agrupar en párrafos
    paragraphs = []
    current_para = []
    for line in lines:
        if line == "":
            if current_para:
                paragraphs.append(current_para)
                current_para = []
        else:
            current_para.append(line)
    if current_para:
        paragraphs.append(current_para)

    slides = []
    for para in paragraphs:
        # Dividir párrafo en chunks de lines_per_slide
        for i in range(0, len(para), lines_per_slide):
            chunk = para[i:i + lines_per_slide]
            if chunk:
                slides.append(chunk)

    return slides


# ─────────────────────────────────────────────
#  3. GENERAR XML PARA OPENLP
# ─────────────────────────────────────────────

def build_openlp_xml(
    title: str,
    lyrics: str,
    author: str = "",
    lines_per_slide: int = 4,
    song_id: str = None,
) -> str:
    """
    Genera XML en el formato OpenLP Songs (.xml).
    Compatible con OpenLP 2.x y 3.x (formato opensong/openlp2).
    """
    if song_id is None:
        song_id = str(uuid.uuid4())

    lines = normalize_lyrics(lyrics)
    slides = segment_into_slides(lines, lines_per_slide)

    # Raíz del documento
    root = Element("song")
    root.set("xmlns", "http://openlyrics.info/namespace/2009/song")
    root.set("version", "0.8")
    root.set("createdIn", "openlp_song_importer")
    root.set("modifiedDate", "2025-01-01T00:00:00")

    # <properties>
    props = SubElement(root, "properties")

    titles_el = SubElement(props, "titles")
    title_el = SubElement(titles_el, "title")
    title_el.text = title

    if author:
        authors_el = SubElement(props, "authors")
        author_el = SubElement(authors_el, "author")
        author_el.set("type", "words")
        author_el.text = author

    # <lyrics>
    lyrics_el = SubElement(root, "lyrics")

    for idx, slide_lines in enumerate(slides, start=1):
        verse = SubElement(lyrics_el, "verse")
        verse.set("name", f"v{idx}")
        verse.set("lang", "es")

        lines_el = SubElement(verse, "lines")
        for i, line in enumerate(slide_lines):
            line_el = SubElement(lines_el, "line")
            line_el.text = line

    # Convertir a string con formato bonito
    raw_xml = tostring(root, encoding="unicode")
    pretty = minidom.parseString(raw_xml).toprettyxml(indent="  ")

    # minidom agrega <?xml ...?> al inicio, lo mantenemos
    return pretty


# ─────────────────────────────────────────────
#  4. SERVIDOR FLASK (API para el frontend)
# ─────────────────────────────────────────────

def run_server(host="0.0.0.0", port=5000):
    """Levanta un servidor Flask con endpoint POST /import"""
    try:
        from flask import Flask, request, jsonify, Response
        from flask_cors import CORS
    except ImportError:
        print("Instalando dependencias del servidor...")
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "flask", "flask-cors", "--quiet"])
        from flask import Flask, request, jsonify, Response
        from flask_cors import CORS

    app = Flask(__name__)
    CORS(app)

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    @app.route("/import", methods=["POST"])
    def import_song():
        data = request.get_json(force=True)

        title = data.get("title", "Sin título")
        author = data.get("author", "")
        lyrics = data.get("lyrics", "")
        lines_per_slide = int(data.get("lines_per_slide", 4))

        if not lyrics:
            return jsonify({"error": "El campo 'lyrics' es requerido"}), 400

        xml_output = build_openlp_xml(
            title=title,
            lyrics=lyrics,
            author=author,
            lines_per_slide=lines_per_slide,
        )

        return Response(xml_output, mimetype="application/xml")

    @app.route("/preview", methods=["POST"])
    def preview_song():
        """Devuelve los slides como JSON (útil para previsualizar en el frontend)"""
        data = request.get_json(force=True)
        lyrics = data.get("lyrics", "")
        lines_per_slide = int(data.get("lines_per_slide", 4))

        if not lyrics:
            return jsonify({"error": "El campo 'lyrics' es requerido"}), 400

        lines = normalize_lyrics(lyrics)
        slides = segment_into_slides(lines, lines_per_slide)

        return jsonify({
            "total_slides": len(slides),
            "slides": [
                {"index": i + 1, "lines": slide_lines}
                for i, slide_lines in enumerate(slides)
            ]
        })

    print(f"\n🎵 OpenLP Song Importer API corriendo en http://{host}:{port}")
    print("  POST /import  → devuelve XML para OpenLP")
    print("  POST /preview → devuelve slides como JSON")
    print("  GET  /health  → status\n")
    app.run(host=host, port=port, debug=False)


# ─────────────────────────────────────────────
#  5. CLI
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Genera XML para OpenLP desde letra de canción")
    parser.add_argument("--title", default="Canción", help="Título de la canción")
    parser.add_argument("--author", default="", help="Autor(es)")
    parser.add_argument("--lyrics", default="", help="Letra de la canción (texto plano)")
    parser.add_argument("--lines", type=int, default=4, help="Líneas por slide (default: 4)")
    parser.add_argument("--output", default="", help="Archivo de salida .xml (default: stdout)")
    parser.add_argument("--server", action="store_true", help="Levantar servidor API")
    parser.add_argument("--port", type=int, default=5000, help="Puerto del servidor (default: 5000)")

    args = parser.parse_args()

    if args.server:
        run_server(port=args.port)
        return

    lyrics = args.lyrics
    if not lyrics:
        print("Pega la letra de la canción (Ctrl+D cuando termines):")
        lyrics = sys.stdin.read()

    xml_result = build_openlp_xml(
        title=args.title,
        author=args.author,
        lyrics=lyrics,
        lines_per_slide=args.lines,
    )

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(xml_result)
        print(f"✅ Guardado en: {args.output}")
    else:
        print(xml_result)


if __name__ == "__main__":
    main()