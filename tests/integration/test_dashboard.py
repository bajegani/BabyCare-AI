"""Synthetic C3-E presentation contracts. Node is optional for the DOM smoke test."""
from collections import Counter
from contextlib import closing
from html.parser import HTMLParser
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from babycare.cli import LiveDriver, main, replay, serving
from babycare.core.config import HOST, load
from babycare.dashboard.server import LocalHTTP, page
from babycare.dashboard.telemetry import Presentation, resources, transport
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, speech, vision
from babycare.transport.client import Client
from babycare.transport.server import Loopback


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.external = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if "id" in fields:
            self.ids[fields["id"]] = (tag, fields)
        if fields.keys() & {"src", "href", "action", "poster", "srcset"}:
            self.external.append(tag)


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = Engine(load())
        display = Presentation()
        cls.frames = [display.frame(engine, state) for state in replay(engine, 120)]
        cls.html = page(cls.frames)
        cls.dom = Markup()
        cls.dom.feed(cls.html)

    def test_navigation_and_mobile(self):
        for view in ("care", "engineering"):
            tag, attrs = self.dom.ids[view+"Button"]
            self.assertEqual(tag, "button")
            self.assertEqual(attrs["aria-controls"], view)
            self.assertIn(view, self.dom.ids)
        self.assertIn("width=device-width", self.html)
        self.assertIn("@media(max-width:650px)", self.html)
        self.assertIn(":focus-visible", self.html)
        self.assertEqual(self.dom.ids["connection"][1]["role"], "status")

    def test_read_only_local(self):
        self.assertFalse(self.dom.external)
        for token in ("http:", "https:", "url(", "@import", "innerHTML", "WebSocket",
                      "getUserMedia", "AudioContext", "<form", "POST", "XMLHttpRequest"):
            self.assertNotIn(token, self.html.replace("location.protocol==='http:'", ""))
        self.assertEqual(self.html.count("fetch("), 1)
        self.assertIn("fetch('/state'", self.html)
        self.assertIn("Physical movement blocked", self.html)
        self.assertIn("SIMULATION ONLY", self.html)

    def test_escape_and_minimize(self):
        engine = Engine(load())
        engine.ingest(speech(0, "TEST_MARKER"), START)
        s = Presentation().frame(engine, engine.snapshot(START))
        self.assertNotIn("TEST_MARKER", page([s]))
        marker = "</script><aside>synthetic</aside>"
        rendered = page([dict(s, reason=marker)])
        self.assertNotIn("</script><aside", rendered)
        self.assertIn(marker.replace("<", r"\u003c"), rendered)
        self.assertNotIn("performance", s)
        self.assertNotIn("transport", s)

    def test_observation_age_and_failure(self):
        self.assertEqual(self.frames[84]["observations"]["pose"]["age_ms"], 10000)
        self.assertEqual(self.frames[84]["workers"]["pose"]["heartbeat_age_ms"], 0)
        self.assertEqual(self.frames[100]["workers"]["audio"]["state"], "timed_out")
        self.assertEqual(self.frames[100]["audio"], {})
        self.assertEqual(self.frames[108]["observations"]["audio"]["age_ms"], 0)

    def test_alert_transitions_bounded_and_detached(self):
        engine = Engine(load())
        display = Presentation()
        for tick in range(30):
            engine.ingest(audio(tick, cry=int(tick%2 == 0)), START+tick)
            state = engine.snapshot(START+tick)
            frame = display.frame(engine, state)
            self.assertEqual(len(frame["alerts"]), min(tick+1, 12))
            self.assertEqual(frame["alerts"][-1]["active"], tick%2 == 0)
            frame["alerts"][-1].clear()
            self.assertEqual(display.frame(engine, state)["alerts"][-1]["clock"], state["clock"])
            self.assertNotIn("alerts", state)

    def test_unknown_resources(self):
        with patch("builtins.open", side_effect=PermissionError), patch("os.listdir", side_effect=PermissionError):
            self.assertTrue(all(x is None for x in resources().values()))

    def test_offline_cli(self):
        with TemporaryDirectory(dir="runtime/cache") as folder:
            root = Path(folder).resolve()
            (root / "runtime/reports").mkdir(parents=True)
            with patch("babycare.cli.ROOT", root), patch("babycare.cli.EventLog"), \
                    patch("sys.argv", ["babycare", "--offline"]), patch("builtins.print"):
                main()
            self.assertEqual((root / "runtime/reports/simulation.html").read_text(), self.html)

    def test_retry_counter_scopes(self):
        server = SimpleNamespace(stats=Counter(accepted=2, heartbeat=1, duplicate=1,
                                               invalid=1, timeouts=3),
                                 peers=set(), admission=Lock(), guard=Lock())
        client = SimpleNamespace(stats=Counter(accepted=1, heartbeat=1, duplicate=1,
                                               retries=1, uncertain=1, errors=1), sock=None)
        self.assertEqual(transport(server, client), dict(
            accepted=3, rejected=2, duplicates=1, acknowledgements=3,
            retries=1, uncertain=1, client_open=False, peers=0))

    def test_live_delivery(self):
        engine = Engine(load())
        driver = LiveDriver(engine)
        display = Presentation()
        with serving(Loopback(driver.accept)) as tcp, closing(Client(tcp.server_address[1])) as client, \
                serving(LocalHTTP(0, {})) as web:
            for tick in (0, 1):
                state = driver.step(tcp, client, tick)
                web.snapshot = display.live(driver, state, tcp, client)
                with closing(HTTPConnection(HOST, web.server_port, timeout=3)) as http:
                    http.request("GET", "/state")
                    response = http.getresponse()
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                    frame = json.load(response)
                self.assertEqual(frame["clock"], state["clock"])
                for key in ("accepted", "acknowledgements"):
                    self.assertEqual(frame["transport"][key], 4*(tick+1))
                self.assertEqual(frame["transport"]["peers"], 1)
                perf = frame["performance"]
                self.assertGreaterEqual(perf["send_ms"], perf["admission_ms"])
                self.assertEqual(perf["cpu_percent"] is None, tick == 0)
            self.assertEqual(client.send(audio(3)), "invalid")
            self.assertEqual(transport(tcp, client)["rejected"], 1)
            self.assertEqual(transport(tcp, client)["acknowledgements"], 9)
        self.assertFalse(tcp.peers)

    @unittest.skipUnless(shutil.which("node"), "Optional local JavaScript runtime unavailable")
    def test_script_rendering(self):
        engine = Engine(load())
        display = Presentation()
        event = audio(0, cry=1)
        event["confidence"] = .1
        engine.ingest(event, START)
        engine.ingest(vision(0), START)
        uncertain = display.frame(engine, engine.snapshot(START))
        from babycare.core.events import REAL
        from babycare.vision.replay import events, observation
        hybrid = Engine(load(), hybrid=True)
        record = dict(provenance=REAL, model_id="replay-last", status="ok", latency_ms=21,
                      **vision(0)["payload"])
        for item in events(0, hybrid.config, observation(record, 0, record["model_id"])):
            hybrid.ingest(item, START)
        demo = Presentation().frame(hybrid, hybrid.snapshot(START))
        script = self.html.split("<script>")[1].split("</script>")[0]
        # Minimal DOM doubles run the shipped script without dependencies or network.
        setup = r"""
const assert=require('node:assert/strict');
class Element {
  children=[];
  style={};
  textContent='';
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this.children=children}
  setAttribute(k,v){this[k]=v}
  getContext(){return context}
  get text(){return this.textContent+this.children.map(c=>c.text).join(' ')}
}
const strokes=[],texts=[],dashes=[];
const context=new Proxy({
  measureText:t=>({width:t.length*10.25}),
  strokeRect(){strokes.push(this.strokeStyle)},
  fillText(t,x,y){if(t!=="SYNTHETIC") texts.push([this.fillStyle,t,x,y])},
  setLineDash(d){dashes.push(d)}
},{get:(target,key)=>target[key]??(()=>{})});
const elements={};
const document={getElementById:id=>elements[id]??=new Element(),createElement:()=>new Element()};
const setInterval=()=>{};
"""
        checks = r"""
assert(!el('content').hidden);
assert.match(el('sources').text,/Supported/);
render(frames[42]);assert.match(el('alert').text,/cry/);
assert.match(el('sources').text,/Unavailable/);
render(frames[61]);assert.match(el('sources').text,/No detection/);
render(frames[100]);assert.match(el('sources').text,/Stale/);
render(uncertain);assert.match(el('sources').text,/Uncertain/);
assert.match(el('alert').text,/unknown/);
el('engineeringButton').onclick();
assert(el('care').hidden);
assert.match(el('performance').text,/Not measured/);
assert.match(el('geometry').text,/Baby/);
assert.deepEqual(fit([1920,1080]),[0,60,1/3]);
assert.deepEqual(fit([480,960]),[200,0,.5]);
for(const frame of frames) assert(valid(frame),frame.clock);
for(const state of ['unseen','starting','recovering','running','degraded','timed_out','disconnected','backoff','exhausted']){
  const frame=structuredClone(frames[0]);
  frame.workers.audio.state=state;
  render(frame);
  assert.equal(!el('content').hidden,state==='running');
  if(state==='running') assert(el('workers').text.includes(state));
}
el('careButton').onclick();
render(frames[100]);assert.match(el('alert').text,/Stale/);
for(const mutate of [s=>s.state='MONITORING',s=>s.alerts=[],s=>delete s.observations,
  s=>delete s.state,s=>s.schema=3,s=>s.state='OTHER',s=>s.observations.audio.status='other',
  s=>s.observations.audio.age_ms=10000,s=>s.audio.cry=NaN,s=>s.workers.audio.alive=false]){
  const frame=structuredClone(frames[42]);mutate(frame);render(frame);
  assert(el('content').hidden);assert.doesNotMatch(el('alert').text,/No active/);
}
const live=(n,id='1')=>({...frames[n],session:id});
receive(live(42),0);assert.match(el('alert').text,/cry/);
receive(live(2),500);assert(el('content').hidden);
receive(live(42),3000);assert.match(el('connection').text,/Stale/);
receive(live(43),4000);assert(!el('content').hidden);
receive(live(0,'2'),5000);assert.match(el('alert').text,/No active/);
receive(live(44),5500);assert(el('content').hidden);
receive(live(1,'2'),6000);assert(!el('content').hidden);
el('engineeringButton').onclick();
for(const s of [null,{}, {...current,is_mock:false},{...current,physical:'ON'},
 {...current,audio:{cry:2}},{...current,timeline:Array(13).fill(current.timeline[0])}]){
  render(s);assert(el('content').hidden);
}
render(frames[9]);assert.match(el('safety').text,/SIMULATED_LULLABY/);
assert.match(el('events').text,/mock request emitted/);
render(demo);
assert(!el('content').hidden);
assert.match(el('mode').text,/HYBRID DEMO/);
assert.match(el('modeDetail').text,/Synthetic audio, pose, and speech/);
assert.match(el('inference').text,/replay-last.*21 ms/);
assert.match(el('geometry').text,/Baby/);
const scene=structuredClone(demo);
scene.detections=palette.map(([class_name],class_id)=>({
  class_name,class_id,confidence:.9264,obb:[70+class_id%4*158,55+Math.floor(class_id/4)*340,90,45,.4]
}));
strokes.length=texts.length=0;
render(scene);
assert(!el('content').hidden);
assert.deepEqual(el('legend').children.map(k=>[k.text,k.style.color]),palette);
assert.deepEqual(strokes.filter((_,i)=>i%2),palette.map(p=>p[1]));
assert.deepEqual(texts.map(([color,t])=>[t,color]),palette.map(([n,c])=>[n+' 0.926',c]));
assert(texts.every(([c,t,x,y])=>x>=0&&y>=19&&x+context.measureText(t).width<=640&&y<480));
assert.deepEqual(el('geometry').children.slice(0,8).map(r=>r.style.borderLeftColor),palette.map(p=>p[1]));
scene.detections[0].confidence=.01;
strokes.length=dashes.length=0;
vision(scene);
assert.deepEqual(dashes,[[6,4]]);
assert.equal(strokes[1],palette[0][1]);
scene.detections[1].class_name='Face';
assert(!valid(scene));
render(demo);
el('careButton').onclick();
assert.match(el('alert').text,/Synthetic audio alert/);
render({...demo,provenance:{...demo.provenance,audio:'REAL_INFERENCE'}});
assert(el('content').hidden);
render(frames[0]);
assert.match(el('mode').text,/SIMULATION ONLY/);
const fetch=async()=>{throw Error()};
const setTimeout=()=>{};
poll().then(()=>{assert(el('content').hidden);assert.match(el('connection').text,/Connection lost/)});

"""
        result = subprocess.run(["node", "-"], input=setup + script + "\nconst uncertain=" +
                                json.dumps(uncertain) + ";\nconst demo=" + json.dumps(demo) + ";\n" + checks, text=True,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])

    def test_large_source_omits_unregistered_pose(self):
        from babycare.simulation.generator import pose
        e = Engine(load())
        large = vision(0)
        large["payload"]["image_size"] = [1920, 1080]
        large["payload"]["detections"][0]["obb"][0] = 1500
        for event in (large, pose(0)):
            self.assertEqual(e.ingest(event, START), "accepted")
        state = e.snapshot(START)
        self.assertTrue(state["points"])
        frame = Presentation().frame(e, state)
        self.assertEqual(frame["image_size"], [1920, 1080])
        self.assertEqual(frame["points"], [])
        self.assertEqual(frame["detections"][0]["obb"][0], 1500)
