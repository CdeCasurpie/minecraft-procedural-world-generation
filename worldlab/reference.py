"""Lectura verificada del JAR instalado y acceso separado al oráculo JVM."""
from __future__ import annotations

from functools import lru_cache
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile

from .core import DATA_VERSION, JAR_SHA1, VERSION


def default_jar():
    return Path.home() / f".minecraft/versions/{VERSION}/{VERSION}.jar"


def default_climate():
    return Path.home() / ".cache/worldlab" / f"climate-{VERSION}-{JAR_SHA1[:10]}.json"


@lru_cache(maxsize=4)
def _read(path, size, mtime, ctime):
    with path.open("rb") as handle:
        actual = file_digest(handle, "sha1").hexdigest()
    if actual != JAR_SHA1:
        raise ValueError(f"El SHA-1 no coincide con Minecraft {VERSION} oficial: {actual}")
    wanted = {"noise", "density_function", "noise_settings", "material_rule"}
    registry = {key: {} for key in wanted}
    with ZipFile(path) as archive:
        version = json.loads(archive.read("version.json"))
        if version["id"] != VERSION or version["world_version"] != DATA_VERSION:
            raise ValueError("Metadatos de worldgen incompatibles")
        for entry in archive.namelist():
            prefix = "data/minecraft/worldgen/"
            if entry.startswith(prefix) and entry.endswith(".json"):
                kind, _, name = entry[len(prefix):-5].partition("/")
                if kind in wanted:
                    registry[kind]["minecraft:" + name] = json.loads(archive.read(entry))
    return registry


def read_registry(path):
    path = Path(path).expanduser().resolve(strict=True)
    st = path.stat()
    return _read(path, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _classpath(jar):
    manifest_path = jar.with_suffix(".json")
    if not manifest_path.is_file():
        raise ValueError("Falta el manifiesto 26.3.json junto al JAR para localizar las bibliotecas")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    root = jar.parents[2] / "libraries"
    libraries = []
    for lib in manifest["libraries"]:
        if not any(rule.get("action") == "allow" and rule.get("os", {}).get("name") == "linux"
                   for rule in lib.get("rules", [])) and lib.get("rules"):
            continue
        artifact = lib.get("downloads", {}).get("artifact", {})
        url = urlsplit(artifact.get("url", ""))
        name = artifact.get("path") or (url.path.lstrip("/") if url.hostname == "libraries.minecraft.net" else "")
        if not name or "natives-" in name:
            continue
        dependency = (root / name).resolve()
        if not dependency.is_relative_to(root.resolve()):
            raise ValueError("Ruta de biblioteca inválida")
        if not dependency.is_file():
            raise ValueError(f"Biblioteca local ausente: {name}")
        if expected := artifact.get("sha1"):
            with dependency.open("rb") as handle:
                if file_digest(handle, "sha1").hexdigest() != expected:
                    raise ValueError(f"Biblioteca local distinta de su manifiesto: {name}")
        libraries.append(dependency)
    return os.pathsep.join(map(str, (jar, *libraries)))


def oracle(jar, command, *args, points=""):
    jar = Path(jar).expanduser().resolve()
    read_registry(jar)
    cp = _classpath(jar)
    source = Path(__file__).parent / "java/WorldLabOracle.java"
    java = shutil.which("java")
    if java is None:
        raise ValueError("Se necesita JDK 25+ en PATH para el oráculo, no para el visor")
    with tempfile.TemporaryDirectory(prefix="worldlab-java-") as folder:
        log = Path(folder) / "log4j2.xml"
        log.write_text('<Configuration status="OFF"><Loggers><Root level="off"/></Loggers></Configuration>',
                       encoding="utf-8")
        env = {**os.environ, "JDK_JAVA_OPTIONS": "", "JAVA_TOOL_OPTIONS": "", "_JAVA_OPTIONS": ""}
        process = subprocess.run(
            [java, "-Xmx768m", "-Djava.awt.headless=true", f"-Dlog4j.configurationFile={log}",
             "-cp", cp, str(source), command, *map(str, args)],
            input=points, text=True, capture_output=True, timeout=180, cwd=folder, env=env, check=False)
    rows = [line.split("\t")[1:] for line in process.stdout.splitlines() if line.startswith("WL\t")]
    if process.returncode or not rows:
        hint = "\n".join((process.stderr or process.stdout).splitlines()[-12:])
        raise ValueError(f"El oráculo JVM no produjo datos ({process.returncode}):\n{hint}")
    return rows


def export_climate(jar, path):
    path = Path(path).expanduser()
    rows = oracle(jar, "climate")
    entries = [[row[0], *map(int, row[1:])] for row in rows]
    data = {"source": "Bootstrap vanilla local", "version": VERSION, "jar_sha1": JAR_SHA1,
            "preset": "minecraft:normal", "entries": entries}
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            json.dump(data, out, separators=(",", ":"))
            out.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return len(entries)


def java_snapshot(jar, path, seed, cx, cz, size):
    path = Path(path).expanduser().absolute()
    path.mkdir(parents=True, exist_ok=False)
    rows = oracle(jar, "sample", seed, path, cx, cz, size)
    if (len(rows) != size * size + 1 or rows[-1] != ["sample", str(size * size)]
        or any(len(row) != 4 or row[0] != "chunk" for row in rows[:-1])):
        raise ValueError("El exportador Java no completó todos los chunks")
    expected = {(int(row[1]), int(row[2])): row[3] for row in rows[:-1]}
    (path / "WORLDLAB_REFERENCE.json").write_text(json.dumps({
        "version": VERSION, "jar_sha1": JAR_SHA1, "seed": str(seed), "preset": "minecraft:normal",
        "stage": "Java getBaseColumn; not a playable save or a chunk that ran the full pipeline",
        "origin_chunk": [cx, cz], "size_chunks": size,
        "serialization": "SerializableChunkData + RegionFile, zlib",
        "decoded_sha256": {f"{x},{z}": digest for (x, z), digest in expected.items()}
    }, indent=2) + "\n", encoding="utf-8")
    return expected
