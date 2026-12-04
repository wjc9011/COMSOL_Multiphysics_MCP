"""Offline tests for the session-free model_dossier tool."""

import os
import sys
import tempfile
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from src.tools.dossier import read_model_dossier


def _write_synthetic_mph(path: str, include_licenses: bool = True) -> None:
    dmodel = """<?xml version="1.0" encoding="UTF-8"?>
<Model>
  <ModelParam>
    <expressions name="U_cell" expr="1.5[V]" descr="Applied voltage"/>
    <expressions name="T0" expr="298.15[K]" descr="Reference temperature"/>
  </ModelParam>
  <Physics tag="tcd" op="TertiaryCurrentDistributionNernstPlanck">
    <PhysicsFeature op="ElectrodeSurface"/>
    <PhysicsFeature op="ElectrodeSurface"/>
    <PhysicsFeature op="Electrolyte"/>
  </Physics>
  <MultiphysicsCoupling tag="nitf1" op="NonIsothermalFlow" name="Nonisothermal Flow 1"/>
  <Material tag="mat1" name="Water, liquid" op="Common"/>
  <Study tag="std1">
    <Step op="CurrentDistributionInitialization"/>
    <Step op="Transient"/>
  </Study>
  <SolverSequence tag="sol1">
    <SolverFeature op="Compile"/>
    <SolverFeature op="Time"/>
  </SolverSequence>
  <explicit geom="geom1" dim="2" entities="1 2 3"/>
  <explicit geom="geom1" dim="1" entities="4 5"/>
</Model>"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("fileversion", "1979:COMSOL 6.3.0.290\n")
        if include_licenses:
            z.writestr("usedlicenses.txt", "COMSOL ELECTROCHEMISTRY\n")
        z.writestr("dmodel.xml", dmodel)
        z.writestr("mesh1.mphbin", b"\x00\x01\x02")


def test_read_synthetic_mph_and_catalog_crossref():
    with tempfile.TemporaryDirectory() as td:
        mph = os.path.join(td, "cell.mph")
        _write_synthetic_mph(mph)
        d = read_model_dossier(mph)
        assert d["success"] is True
        assert d["file"] == "cell.mph"
        assert "6.3" in d["fileversion"]
        assert d["licenses"] == ["COMSOL", "ELECTROCHEMISTRY"]
        assert d["blobs"] == ["mesh1.mphbin"]
        assert d["parameters"]["U_cell"] == {"expr": "1.5[V]", "descr": "Applied voltage"}
        assert len(d["physics"]) == 1
        phys = d["physics"][0]
        assert phys["tag"] == "tcd"
        assert phys["n_features"] == 3
        assert phys["feature_types"] == {"ElectrodeSurface": 2, "Electrolyte": 1}
        assert phys["in_catalog"] is True
        assert phys["module"]
        assert d["multiphysics"] == [
            {"tag": "nitf1", "type": "NonIsothermalFlow", "name": "Nonisothermal Flow 1"}
        ]
        assert d["materials"] == [{"tag": "mat1", "name": "Water, liquid", "type": "Common"}]
        assert d["studies"] == {"std1": ["CurrentDistributionInitialization", "Transient"]}
        assert d["solver_sequences"] == {"sol1": {"n_features": 2, "top_types": ["Compile", "Time"]}}
        assert d["n_explicit_selections"] == 2
        assert d["explicit_selections"][0]["n_entities"] == 3


def test_max_selections_truncation():
    with tempfile.TemporaryDirectory() as td:
        mph = os.path.join(td, "cell.mph")
        _write_synthetic_mph(mph)
        d = read_model_dossier(mph, max_selections=1)
        assert d["success"] is True
        assert d["n_explicit_selections"] == 2
        assert len(d["explicit_selections"]) == 1


def test_optional_members_and_error_handling():
    with tempfile.TemporaryDirectory() as td:
        minimal = os.path.join(td, "minimal.mph")
        _write_synthetic_mph(minimal, include_licenses=False)
        ok = read_model_dossier(minimal)
        assert ok["success"] is True and ok["licenses"] == []

        missing = read_model_dossier(os.path.join(td, "missing.mph"))
        assert missing["success"] is False and "not found" in missing["error"].lower()

        bad_zip = os.path.join(td, "bad.mph")
        with open(bad_zip, "w", encoding="utf-8") as f:
            f.write("not a zip")
        err_zip = read_model_dossier(bad_zip)
        assert err_zip["success"] is False and "zip" in err_zip["error"].lower()

        no_xml = os.path.join(td, "no_xml.mph")
        with zipfile.ZipFile(no_xml, "w") as z:
            z.writestr("fileversion", "1979\n")
        err_xml = read_model_dossier(no_xml)
        assert err_xml["success"] is False and "dmodel.xml" in err_xml["error"]


def test_repo_sample_mph():
    sample = os.path.join(REPO_ROOT, "2D_Solenoid.mph")
    if os.path.isfile(sample):
        d = read_model_dossier(sample)
        assert d["success"] is True
        assert d["fileversion"]
        assert len(d["parameters"]) >= 1


if __name__ == "__main__":
    for name, fn in sorted({k: v for k, v in globals().items()
                            if k.startswith("test_") and callable(v)}.items()):
        fn()
        print(f"PASS {name}")
    print("all model_dossier tests passed")
