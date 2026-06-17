from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .config_loader import config_to_dict, load_config, save_config
from .models import Direction, LatencyProfile, Protocol, Rule, SimulatorConfig
from .simulator import LatencySimulator


class RulePayload(BaseModel):
    name: str
    devices: list[str] = Field(default_factory=list)
    ports: list[int] = Field(default_factory=list)
    protocol: str = "any"
    direction: str = "both"
    enabled: bool = True
    delay_ms: float = 0
    jitter_ms: float = 0
    loss_percent: float = 0


class ConfigPayload(BaseModel):
    interface: str | None = None
    web_host: str = "127.0.0.1"
    web_port: int = 8765
    default_profile: dict[str, float] = Field(default_factory=dict)
    rules: list[RulePayload] = Field(default_factory=list)


def _payload_to_config(payload: ConfigPayload) -> SimulatorConfig:
    default = payload.default_profile or {}
    config = SimulatorConfig(
        interface=payload.interface,
        web_host=payload.web_host,
        web_port=payload.web_port,
        default_profile=LatencyProfile(
            delay_ms=float(default.get("delay_ms", 0)),
            jitter_ms=float(default.get("jitter_ms", 0)),
            loss_percent=float(default.get("loss_percent", 0)),
        ),
        rules=[
            Rule(
                name=rule.name,
                devices=rule.devices,
                ports=rule.ports,
                protocol=Protocol(rule.protocol),
                direction=Direction(rule.direction),
                enabled=rule.enabled,
                profile=LatencyProfile(
                    delay_ms=rule.delay_ms,
                    jitter_ms=rule.jitter_ms,
                    loss_percent=rule.loss_percent,
                ),
            )
            for rule in payload.rules
        ],
    )
    config.validate()
    return config


def create_app(config_path: Path, simulator: LatencySimulator, config: SimulatorConfig) -> FastAPI:
    app = FastAPI(title="NetLag Control Panel", version="0.1.0")
    lock = threading.Lock()

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML_PAGE

    @app.get("/api/config")
    def get_config() -> dict[str, Any]:
        with lock:
            current = load_config(config_path)
        return config_to_dict(current)

    @app.put("/api/config")
    def put_config(payload: ConfigPayload) -> dict[str, str]:
        new_config = _payload_to_config(payload)
        with lock:
            save_config(config_path, new_config)
            simulator.reload(new_config)
        return {"status": "ok"}

    @app.get("/api/stats")
    def get_stats() -> dict[str, Any]:
        return simulator.stats.snapshot()

    @app.post("/api/reload")
    def reload_config() -> dict[str, str]:
        with lock:
            current = load_config(config_path)
            simulator.reload(current)
        return {"status": "reloaded"}

    return app


def start_web_server(
    config_path: Path,
    simulator: LatencySimulator,
    config: SimulatorConfig,
) -> uvicorn.Server:
    app = create_app(config_path, simulator, config)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=config.web_host,
            port=config.web_port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, name="netlag-web", daemon=True)
    thread.start()
    return server


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>NetLag Control Panel</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0f1419;
      --panel: #1a2332;
      --border: #2d3a4d;
      --text: #e7eef7;
      --muted: #93a4ba;
      --accent: #4da3ff;
      --danger: #ff6b6b;
      --ok: #6ee7a8;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", system-ui, sans-serif;
      background: linear-gradient(180deg, #0b1017, var(--bg));
      color: var(--text);
      min-height: 100vh;
    }
    main { max-width: 1100px; margin: 0 auto; padding: 24px; }
    h1 { margin: 0 0 8px; font-size: 1.8rem; }
    p.lead { color: var(--muted); margin-top: 0; }
    .grid { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
    }
    .stats { display: flex; flex-wrap: wrap; gap: 12px; }
    .stat {
      flex: 1 1 120px;
      background: #121923;
      border-radius: 10px;
      padding: 12px;
      border: 1px solid var(--border);
    }
    .stat .label { color: var(--muted); font-size: 0.85rem; }
    .stat .value { font-size: 1.4rem; font-weight: 700; margin-top: 4px; }
    table { width: 100%; border-collapse: collapse; margin-top: 12px; }
    th, td { border-bottom: 1px solid var(--border); padding: 8px; text-align: left; }
    th { color: var(--muted); font-size: 0.85rem; }
    input, select {
      width: 100%;
      background: #101722;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px;
    }
    button {
      background: var(--accent);
      color: #04101f;
      border: none;
      border-radius: 8px;
      padding: 10px 14px;
      font-weight: 700;
      cursor: pointer;
    }
    button.secondary { background: #243247; color: var(--text); }
    button.danger { background: var(--danger); color: white; }
    .toolbar { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
    .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.8rem; }
    .pill.on { background: rgba(110, 231, 168, 0.15); color: var(--ok); }
    .pill.off { background: rgba(255, 107, 107, 0.15); color: var(--danger); }
    .form-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
      gap: 10px;
      margin-top: 12px;
    }
    label { display: block; font-size: 0.85rem; color: var(--muted); margin-bottom: 4px; }
  </style>
</head>
<body>
  <main>
    <h1>NetLag Control Panel</h1>
    <p class="lead">Apply delay, jitter, and packet loss to specific devices and ports for console testing.</p>

    <section class="grid">
      <div class="card">
        <h2>Live Stats</h2>
        <div class="stats" id="stats"></div>
        <div class="toolbar">
          <button class="secondary" onclick="reloadConfig()">Reload Rules</button>
        </div>
      </div>
      <div class="card">
        <h2>Default Profile</h2>
        <div class="form-grid">
          <div><label>Delay (ms)</label><input id="default_delay" type="number" min="0" step="1" /></div>
          <div><label>Jitter (ms)</label><input id="default_jitter" type="number" min="0" step="1" /></div>
          <div><label>Loss (%)</label><input id="default_loss" type="number" min="0" max="100" step="0.1" /></div>
        </div>
      </div>
    </section>

    <section class="card" style="margin-top:16px">
      <h2>Rules</h2>
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Devices</th>
            <th>Ports</th>
            <th>Protocol</th>
            <th>Delay</th>
            <th>Jitter</th>
            <th>Loss</th>
            <th>Status</th>
            <th></th>
          </tr>
        </thead>
        <tbody id="rules"></tbody>
      </table>
      <div class="toolbar">
        <button onclick="addRule()">Add Rule</button>
        <button onclick="saveConfig()">Save & Apply</button>
      </div>
    </section>
  </main>

  <script>
    let config = null;

    async function fetchConfig() {
      const response = await fetch('/api/config');
      config = await response.json();
      render();
    }

    async function fetchStats() {
      const response = await fetch('/api/stats');
      const stats = await response.json();
      const container = document.getElementById('stats');
      container.innerHTML = Object.entries(stats).map(([key, value]) => `
        <div class="stat">
          <div class="label">${key.replaceAll('_', ' ')}</div>
          <div class="value">${value ?? '-'}</div>
        </div>
      `).join('');
    }

    function render() {
      document.getElementById('default_delay').value = config.default_profile.delay_ms;
      document.getElementById('default_jitter').value = config.default_profile.jitter_ms;
      document.getElementById('default_loss').value = config.default_profile.loss_percent;

      const tbody = document.getElementById('rules');
      tbody.innerHTML = config.rules.map((rule, index) => `
        <tr>
          <td><input value="${rule.name}" onchange="updateRule(${index}, 'name', this.value)" /></td>
          <td><input value="${rule.devices.join(', ')}" onchange="updateRule(${index}, 'devices', this.value)" /></td>
          <td><input value="${rule.ports.join(', ')}" onchange="updateRule(${index}, 'ports', this.value)" /></td>
          <td>
            <select onchange="updateRule(${index}, 'protocol', this.value)">
              ${['any','tcp','udp','icmp'].map(p => `<option ${rule.protocol===p?'selected':''}>${p}</option>`).join('')}
            </select>
          </td>
          <td><input type="number" min="0" value="${rule.delay_ms}" onchange="updateRule(${index}, 'delay_ms', this.value)" /></td>
          <td><input type="number" min="0" value="${rule.jitter_ms}" onchange="updateRule(${index}, 'jitter_ms', this.value)" /></td>
          <td><input type="number" min="0" max="100" step="0.1" value="${rule.loss_percent}" onchange="updateRule(${index}, 'loss_percent', this.value)" /></td>
          <td><span class="pill ${rule.enabled ? 'on' : 'off'}">${rule.enabled ? 'enabled' : 'disabled'}</span></td>
          <td><button class="danger" onclick="removeRule(${index})">Delete</button></td>
        </tr>
      `).join('');
    }

    function updateRule(index, field, value) {
      const rule = config.rules[index];
      if (field === 'devices') {
        rule.devices = value.split(',').map(v => v.trim()).filter(Boolean);
      } else if (field === 'ports') {
        rule.ports = value.split(',').map(v => parseInt(v.trim(), 10)).filter(v => !Number.isNaN(v));
      } else if (field === 'delay_ms' || field === 'jitter_ms' || field === 'loss_percent') {
        rule[field] = parseFloat(value);
      } else {
        rule[field] = value;
      }
    }

    function addRule() {
      config.rules.push({
        name: 'New Rule',
        devices: [],
        ports: [],
        protocol: 'any',
        direction: 'both',
        enabled: true,
        delay_ms: 50,
        jitter_ms: 15,
        loss_percent: 1
      });
      render();
    }

    function removeRule(index) {
      config.rules.splice(index, 1);
      render();
    }

    async function saveConfig() {
      config.default_profile = {
        delay_ms: parseFloat(document.getElementById('default_delay').value),
        jitter_ms: parseFloat(document.getElementById('default_jitter').value),
        loss_percent: parseFloat(document.getElementById('default_loss').value)
      };
      await fetch('/api/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
      });
      await fetchConfig();
    }

    async function reloadConfig() {
      await fetch('/api/reload', { method: 'POST' });
      await fetchConfig();
    }

    fetchConfig();
    setInterval(fetchStats, 1000);
  </script>
</body>
</html>
"""
