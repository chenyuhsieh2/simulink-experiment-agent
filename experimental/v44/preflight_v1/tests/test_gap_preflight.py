"""Synthetic source/receipt unit tests. These do not execute MATLAB."""
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import gap_preflight as g

# Minimal synthetic pattern fixture, not the MathWorks source file.
FIXTURE=f"""function [scenario, egoVehicle] = {g.BASE}()
egoVehicle = mock('Position', [20 0 0]);
waypoints = [20 0 0; 150 0 0];
speed = 13.89;
target = mock('Position', [36.7 0 0]);
waypoints = [36.7 0 0;
    90 0 0;
    106 0 0];
speed = [13.89;13.89;0];
"""
FIELDS=['TimeSeconds','BaseEgoX','VariantEgoX','BaseTargetX','VariantTargetX','BaseEgoSpeed','VariantEgoSpeed','BaseTargetSpeed','VariantTargetSpeed']

def setup_geometry(run, delta=5):
    r=dict(schema_version=g.VERSION, matlab_release="2024b",base_function=g.BASE,
           variant_function=g.VARIANT,delta_m=delta,geometry_pass=True,sim_called=False,
           base_reference_dx_m=16.7,variant_reference_dx_m=16.7+delta,target_initial_shift_m=delta,
           scenario_stop_time_s=7.2,sample_time_s=.05,geometry_samples=2,last_geometry_time_s=.05)
    r.update({k:0.0 for k in ("max_target_offset_error_m","max_ego_position_difference_m",
          "max_target_velocity_difference_mps","max_ego_velocity_difference_mps",
          "max_target_yaw_difference_deg","max_ego_yaw_difference_deg","max_time_difference_s")})
    g.write_json(run/"geometry_result.json",r)
    with (run/"scenario_geometry.csv").open("w",newline="") as f:
        w=csv.writer(f);w.writerow(FIELDS);w.writerows([[0,20,20,36.7,36.7+delta,13.89,13.89,13.89,13.89],
                [.05,20.6945,20.6945,37.3945,37.3945+delta,13.89,13.89,13.89,13.89]])

class TestGap(unittest.TestCase):
    def test_shift_5(self):
        s=g.patch_source(FIXTURE,5)
        self.assertIn(g.VARIANT+"()",s);self.assertIn("A44_VARIANT_FACTORY_CALLED delta_m=5",s)
        self.assertIn("'Position', [41.7 0 0]",s)
        self.assertIn("waypoints = [41.7 0 0;\n    95 0 0;\n    111 0 0]",s)
        self.assertIn("'Position', [20 0 0]",s)
        self.assertIn("speed = [13.89;13.89;0];",s)
    def test_zero_only_name_and_marker(self):
        s=g.patch_source(FIXTURE,0)
        self.assertEqual(s.replace(g.VARIANT,g.BASE).replace("fprintf('A44_VARIANT_FACTORY_CALLED delta_m=0\\n');\n",""),FIXTURE)
    def test_shift_2(self):
        s=g.patch_source(FIXTURE,2)
        self.assertIn("[38.7 0 0;\n    92 0 0;\n    108 0 0]",s)
    def test_invalid_delta(self):
        for x in [-1,4,6,5.0,True,"5"]:
            with self.subTest(x=x),self.assertRaises(ValueError):g.patch_source(FIXTURE,x)
    def test_reject_changed_pattern(self):
        for s in [FIXTURE.replace(g.BASE,"other"),FIXTURE.replace("36.7 0 0]", "36.8 0 0]"),FIXTURE.replace("90 0 0","91 0 0"),FIXTURE+FIXTURE]:
            with self.assertRaises(ValueError):g.patch_source(s,5)
    def test_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"original";root.mkdir();out=Path(d)/"out"
            with patch.object(g,"source_hashes",return_value={"model":"wrong"}):
                with self.assertRaises(ValueError):g.prepare(root,out,5)
            self.assertFalse(out.exists())
    def test_output_under_source_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(ValueError):g.prepare(root,root/"output",5)
    def test_prepare_fixture_source_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"original";src=root/"AEBTestScenarios"/"AutonomousEmergencyBraking"/(g.BASE+".m")
            src.parent.mkdir(parents=True);src.write_text(FIXTURE)
            before=g.sha256(src)
            with patch.object(g,"source_hashes",return_value=g.TRUSTED):
                run,variant,config=g.prepare(root,Path(d)/"out",5)
            self.assertEqual(g.sha256(src),before);self.assertEqual(config["variant_sha256"],g.sha256(variant))
            self.assertEqual(variant.read_text(),g.patch_source(FIXTURE,5))
    def test_geometry_verify_and_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            run=Path(d);setup_geometry(run)
            self.assertEqual(g.verify_geometry(run,{"delta_m":5})["geometry_samples"],2)
            p=run/"scenario_geometry.csv";p.write_text(p.read_text().replace("42.3945","43.3945"))
            with self.assertRaises(ValueError):g.verify_geometry(run,{"delta_m":5})
    def test_setup_marker_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            run=Path(d);r=dict(schema_version=g.VERSION,matlab_release="2024b",variant_function=g.VARIANT,
            delta_m=5,solver="ode45",stop_time_setting="inf",simulation_mode="normal",sim_called=False,
            variant_path_verified=True,setup_used_variant_factory=True)
            g.write_json(run/"setup_result.json",r);p=run/"helper_trace.txt";p.write_text("A44_VARIANT_FACTORY_CALLED delta_m=5")
            self.assertTrue(g.verify_setup(run,{"delta_m":5})["setup_used_variant_factory"])
            p.write_text("nothing")
            with self.assertRaises(ValueError):g.verify_setup(run,{"delta_m":5})
            r["setup_used_variant_factory"]=False;g.write_json(run/"setup_result.json",r)
            self.assertFalse(g.verify_setup(run,{"delta_m":5})["setup_used_variant_factory"])
