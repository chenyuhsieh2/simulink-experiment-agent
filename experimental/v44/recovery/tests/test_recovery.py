"""Synthetic tests; do not launch MATLAB or decode actual MAT."""
from pathlib import Path
import tempfile
import unittest
import recover_control as r
import gap_preflight as g
import replay_core as replay

class TestRecovery(unittest.TestCase):
    def fixture(self,out):
        raw=out/"input.mat";model=out/"model.slx"
        series=[]
        for name in replay.SIGNALS:
            unit={"yaw_rate":"deg/s","ego_velocity":"m/s"}.get(name,"unrecorded")
            vals=[0,0] if name in ("aeb_status","collision") else [1,2]
            series.append(dict(name=name,unit=unit,time_unit="seconds",time=[0,.05],values=vals,source_block="synthetic"))
        data=dict(schema_version=r.SCHEMA,matlab_release="2024b",scenario_function=g.BASE,
                  variant_function=g.VARIANT,offset_m=0,solver="ode45",stop_time_setting="inf",
                  simulation_mode="normal",model_file=str(model),stop_event="ModelStop",
                  stop_description="AEBTestBench/Metrics Assessment/Stop Simulation",
                  original_sim_elapsed_seconds=62.441881,sim_called_during_recovery=False,series=series)
        rec=dict(schema_version=r.SCHEMA,status="MAT_READ_AND_JSON_VERIFIED",verified_signals=8,
                 sim_called_during_recovery=False,raw_input=str(raw))
        g.write_json(out/"recovered_signals.json",data);g.write_json(out/"matlab_recovery_receipt.json",rec)
        return raw,model,data,rec
    def test_recovered_data_and_csv(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out)
            _,series=r.recovered_signal_set(out,raw,model)
            self.assertEqual(r.export_csv(out,series),8)
            self.assertTrue(all(x["status"]=="PASS" for x in replay.compare(series,series)))
    def test_wrong_offset(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out);data["offset_m"]=5
            g.write_json(out/"recovered_signals.json",data)
            with self.assertRaises(ValueError):r.recovered_signal_set(out,raw,model)
    def test_no_sim_flag_required(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out);rec["sim_called_during_recovery"]=True
            g.write_json(out/"matlab_recovery_receipt.json",rec)
            with self.assertRaises(ValueError):r.recovered_signal_set(out,raw,model)
    def test_missing_signal(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out);data["series"].pop()
            g.write_json(out/"recovered_signals.json",data)
            with self.assertRaises(ValueError):r.recovered_signal_set(out,raw,model)
    def test_invalid_discrete(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out)
            next(s for s in data["series"] if s["name"]=="collision")["values"]=[0,2]
            g.write_json(out/"recovered_signals.json",data)
            with self.assertRaises(ValueError):r.recovered_signal_set(out,raw,model)
    def test_wrong_stop(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out);data["stop_event"]="StopTime"
            g.write_json(out/"recovered_signals.json",data)
            with self.assertRaises(ValueError):r.recovered_signal_set(out,raw,model)
    def test_wrong_raw(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out);rec["raw_input"]=str(out/"other.mat")
            g.write_json(out/"matlab_recovery_receipt.json",rec)
            with self.assertRaises(ValueError):r.recovered_signal_set(out,raw,model)
    def test_mismatched_samples(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out);data["series"][0]["values"].append(1)
            g.write_json(out/"recovered_signals.json",data)
            with self.assertRaises(ValueError):r.recovered_signal_set(out,raw,model)
    def test_wrong_original(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            with self.assertRaises(ValueError):r.verify_inputs(out,out,out)
    def test_replay_catches_difference(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);raw,model,data,rec=self.fixture(out);_,a=r.recovered_signal_set(out,raw,model)
            data["series"][0]["values"]=[1,3];g.write_json(out/"recovered_signals.json",data)
            _,b=r.recovered_signal_set(out,raw,model)
            self.assertEqual(sum(x["status"]=="PASS" for x in replay.compare(a,b)),7)
