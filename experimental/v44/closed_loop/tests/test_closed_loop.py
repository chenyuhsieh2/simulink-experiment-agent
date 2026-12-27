"""Synthetic tests only; no MATLAB execution."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import run_closed_loop as r
import gap_preflight as g

def signals(shift=0,wrong_signal=None):
    s={}
    for name in r.SIGNALS:
        unit={"ego_velocity":"m/s","yaw_rate":"deg/s"}.get(name,"unrecorded")
        s[name]=(unit,[(i*.05,12.+shift if name=="headway" else (float(i) if name not in ("collision","aeb_status") else 0.)) for i in range(21)])
    if wrong_signal:
        unit,pts=s[wrong_signal];s[wrong_signal]=(unit,[(t,y+1) for t,y in pts])
    return s

class TestClosedLoop(unittest.TestCase):
    def test_zero_replay_pass(self):
        a=signals()
        out=r.zero_replay(a,a)
        self.assertEqual(out["status"],"PASS_NUMERICAL_REPLAY")
        self.assertEqual(out["signals_passed"],8)
    def test_zero_replay_gate_wrong_signal(self):
        out=r.zero_replay(signals(),signals(wrong_signal="ego_velocity"))
        self.assertEqual(out["status"],"REVIEW_REPLAY")
        self.assertEqual(out["signals_passed"],7)
    def test_effect_pass(self):
        out=r.pair_comparison(signals(),signals(5))
        self.assertEqual(out["status"],"PASS_EFFECT_CHECK")
        self.assertEqual(out["early_headway_effect"]["median_raw_delta"],5)
    def test_effect_unchanged(self):
        self.assertEqual(r.pair_comparison(signals(),signals())["status"],"REVIEW_EFFECT")
    def test_effect_no_resample(self):
        a,b=signals(),signals(5)
        u,p=b["headway"];b["headway"]=(u,[(t+.001,v) for t,v in p])
        with self.assertRaises(ValueError):r.early_headway(a,b)
    def test_effect_wrong_unit(self):
        a,b=signals(),signals(5)
        u,p=b["headway"];b["headway"]=("m",p)
        with self.assertRaises(ValueError):r.early_headway(a,b)
    def test_manifest_and_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            run=Path(d)
            for n in r.EXPECTED:
                p=run/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(n)
            entries=r.record_files(run);h=r.sha(run/"closed_loop_manifest.json")
            self.assertEqual(r.verify_records(run,h),len(entries))
            (run/"geometry_result.json").write_text("changed")
            with self.assertRaises(ValueError):r.verify_records(run,h)
    def test_manifest_incomplete(self):
        with tempfile.TemporaryDirectory() as d:
            run=Path(d);r.record_files(run);h=r.sha(run/"closed_loop_manifest.json")
            with self.assertRaises(ValueError):r.verify_records(run,h)
    def test_baseline_exact_id_gate(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):r.baseline_checked(Path(d))
    def test_both_stage_stops_after_bad_control(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pair=root/"pair";pair.mkdir()
            control=pair/"control";control.mkdir()
            cert={"status":"COMPLETED","manifest_sha256":"dummy","delta_m":0}
            args=["run_closed_loop.py","--stage","both","--example-root",str(root),
                  "--output-root",str(root),"--baseline",str(root),"--matlab","dummy"]
            with patch("sys.argv",args),patch.object(g,"matlab_path",return_value=root),patch.object(g,"source_hashes",return_value=g.TRUSTED),patch.object(r,"baseline_checked",return_value=(signals(),{})),patch.object(r,"make_pair_dir",return_value=pair),patch.object(r,"export_baseline_receipt"),patch.object(r,"run_one",return_value=(control,cert)) as launch,patch.object(r.replay,"read_signal_set",return_value=signals(wrong_signal="ego_velocity")),patch.object(r,"portable_zip") as packed:
                self.assertEqual(r.main(),1)
                self.assertEqual(launch.call_count,1)
                self.assertEqual(packed.call_args.args[2]["status"],"REVIEW_CONTROL_REPLAY")

    def test_both_stage_stops_after_failed_control(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pair=root/"pair";pair.mkdir();control=pair/"control";control.mkdir()
            cert={"status":"FAILED","manifest_sha256":"dummy","delta_m":0}
            args=["run_closed_loop.py","--stage","both","--example-root",str(root),
                  "--output-root",str(root),"--baseline",str(root),"--matlab","dummy"]
            with patch("sys.argv",args),patch.object(g,"matlab_path",return_value=root),patch.object(g,"source_hashes",return_value=g.TRUSTED),patch.object(r,"baseline_checked",return_value=(signals(),{})),patch.object(r,"make_pair_dir",return_value=pair),patch.object(r,"export_baseline_receipt"),patch.object(r,"run_one",return_value=(control,cert)) as launch,patch.object(r,"portable_zip") as packed:
                self.assertEqual(r.main(),1)
                self.assertEqual(launch.call_count,1)
                self.assertEqual(packed.call_args.args[2]["status"],"FAILED")
