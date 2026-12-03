"""Offline .mph model dossier tool (no COMSOL session or license required).

Reads a COMSOL .mph archive directly as a standard ZIP file and extracts its
high-level structure from ``dmodel.xml``, ``fileversion``, and
``usedlicenses.txt``. Physics interface types are cross-referenced against the
bundled static catalog (``src/resources/static_catalog/physics_interfaces.json``)
when available.
"""

import json
import os
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

_CATALOG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "resources",
    "static_catalog",
    "physics_interfaces.json",
)


def _catalog_index() -> dict:
    """Load interface id -> {module, license, catalog_features} from static catalog."""
    if not os.path.isfile(_CATALOG_PATH):
        return {}
    idx = {}
    with open(_CATALOG_PATH, encoding="utf-8") as f:
        for entry in json.load(f):
            idx[entry["id"]] = {
                "module": entry.get("module"),
                "license": entry.get("license"),
                "catalog_features": len(entry.get("features", [])),
            }
    return idx


def read_model_dossier(model_path: str, max_selections: int = 40) -> dict:
    """Extract an offline structural summary from a .mph file without COMSOL."""
    if not model_path or not os.path.isfile(model_path):
        return {"success": False, "error": f"Model file not found: {model_path}"}

    try:
        with zipfile.ZipFile(model_path) as z:
            names = z.namelist()
            name_set = set(names)
            if "dmodel.xml" not in name_set:
                return {
                    "success": False,
                    "error": f"dmodel.xml not found in archive: {model_path}",
                }
            fileversion = (
                z.read("fileversion").decode("utf-8", "replace").strip()
                if "fileversion" in name_set
                else ""
            )
            licenses = (
                z.read("usedlicenses.txt").decode("utf-8", "replace").split()
                if "usedlicenses.txt" in name_set
                else []
            )
            blobs = [n for n in names if n.endswith(".mphbin")]
            dmodel_xml = z.read("dmodel.xml").decode("utf-8", "replace")
    except zipfile.BadZipFile:
        return {"success": False, "error": f"Invalid .mph ZIP archive: {model_path}"}
    except OSError as exc:
        return {"success": False, "error": f"Failed to read model file: {exc}"}

    try:
        root = ET.fromstring(dmodel_xml)
    except ET.ParseError as exc:
        return {"success": False, "error": f"Failed to parse dmodel.xml: {exc}"}

    params = {}
    for el in root.iter("ModelParam"):
        for ex in el.iter("expressions"):
            name = ex.get("name")
            expr = ex.get("expr")
            if name and expr is not None:
                params[name] = {"expr": expr, "descr": ex.get("descr", "")}

    cat = _catalog_index()
    physics = []
    for el in root.iter("Physics"):
        feats = Counter()
        for sub in el.iter("PhysicsFeature"):
            ftype = sub.get("op") or sub.get("type")
            if ftype:
                feats[ftype] += 1
        ptype = el.get("op")
        item = {
            "tag": el.get("tag"),
            "type": ptype,
            "n_features": sum(feats.values()),
            "feature_types": dict(feats),
            "in_catalog": ptype in cat,
        }
        item.update(cat.get(ptype, {}))
        physics.append(item)

    multiphysics = []
    for el in root.iter("MultiphysicsCoupling"):
        multiphysics.append({
            "tag": el.get("tag"),
            "type": el.get("op"),
            "name": el.get("name") or "",
        })

    materials = []
    for el in root.iter("Material"):
        materials.append({
            "tag": el.get("tag"),
            "name": el.get("name") or "",
            "type": el.get("op") or "?",
        })

    studies = defaultdict(list)
    for el in root.iter("Study"):
        tag = el.get("tag")
        for st in el.iter():
            stype = st.get("op") or ""
            if stype and stype != "Study":
                studies[tag].append(stype)

    solvers = {}
    for ss in root.iter("SolverSequence"):
        features = list(ss.iter("SolverFeature"))
        solvers[ss.get("tag")] = {
            "n_features": len(features),
            "top_types": [(f.get("op") or f.tag) for f in features[:6]],
        }

    sels = []
    for el in root.iter("explicit"):
        sels.append({
            "geom": el.get("geom"),
            "dim": el.get("dim"),
            "n_entities": len((el.get("entities") or "").split()),
        })

    limit = max(0, int(max_selections))
    return {
        "success": True,
        "file": os.path.basename(model_path),
        "size_kb": os.path.getsize(model_path) // 1024,
        "fileversion": fileversion,
        "licenses": licenses,
        "blobs": blobs,
        "parameters": params,
        "physics": physics,
        "multiphysics": multiphysics,
        "materials": materials,
        "studies": dict(studies),
        "solver_sequences": solvers,
        "explicit_selections": sels[:limit],
        "n_explicit_selections": len(sels),
    }


def register_dossier_tools(mcp) -> None:
    """Register session-free offline .mph inspection tools."""

    @mcp.tool()
    def model_dossier(model_path: str, max_selections: int = 40) -> dict:
        """Inspect any COMSOL .mph file offline WITHOUT starting a COMSOL session
        or consuming a license.

        Reads the .mph ZIP archive (dmodel.xml, fileversion, usedlicenses.txt)
        and returns COMSOL version, required licenses, global parameters,
        physics interfaces (cross-checked against the static catalog for module
        and license info), multiphysics couplings, materials, study steps,
        solver sequences, and explicit selection counts.

        Use this to triage or understand an unfamiliar .mph file in milliseconds
        before spending time and a license loading it via model_load.

        Args:
            model_path: Path to the .mph file on disk
            max_selections: Max explicit selection entries to return (default 40)
        """
        return read_model_dossier(model_path, max_selections=max_selections)
