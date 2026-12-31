#include "softap_server.h"

// Arduino.h ve WiFi.h, lwIP INADDR_NONE makro cakismasini onlemek icin
// esp_http_server.h'den ONCE dahil edilmelidir.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <esp_http_server.h>
#include <esp_wifi.h>

#include "camera_module.h"
#include "config.h"
#include "pins.h"
#include "robot_state.h"

namespace {

CameraModule* g_apCamera = nullptr;
RobotState*   g_apState  = nullptr;

const char kSoftApHtml[] PROGMEM = R"rawliteral(<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<title>PorsukRobot — Mod 0 SoftAP</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#0b1120;color:#e2e8f0;font-family:system-ui,sans-serif;padding:10px}
.wrap{max-width:520px;margin:0 auto;display:flex;flex-direction:column;gap:10px}
.bar{display:flex;justify-content:space-between;align-items:center;background:#151e30;padding:8px 12px;border-radius:12px;border:1px solid #263554;font-size:.82rem;font-weight:600}
.tag{background:#0ea5e926;color:#38bdf8;padding:3px 9px;border-radius:99px;font-size:.74rem}
.cam{width:100%;aspect-ratio:4/3;background:#020617;border-radius:12px;border:1px solid #263554;object-fit:contain;display:block}
.card{background:#151e30;border:1px solid #263554;border-radius:12px;padding:12px}
.dpad{display:grid;grid-template-columns:repeat(3,1fr);grid-template-rows:repeat(3,54px);gap:8px;max-width:250px;margin:0 auto;touch-action:none;user-select:none}
button{border:1px solid #334155;background:#1e293b;color:#e2e8f0;border-radius:11px;font:600 .86rem system-ui;cursor:pointer;touch-action:none}
button:active{background:#0ea5e9;color:#fff}.stop{background:#7f1d1d;color:#fecaca;border-color:#dc2626}
.up{grid-column:2;grid-row:1}.lt{grid-column:1;grid-row:2}.ct{grid-column:2;grid-row:2}.rt{grid-column:3;grid-row:2}.dn{grid-column:2;grid-row:3}
.row{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:8px;font-size:.8rem}
input[type=range]{flex:1;accent-color:#38bdf8}.warn{background:#b45309;color:#fff;padding:7px 10px;border-radius:9px;font-size:.8rem;font-weight:600;display:none}
</style>
</head>
<body>
<div class="wrap">
  <div class="bar"><span>PorsukRobot</span><span class="tag">Mod 0 · Direkt SoftAP</span><span id="bat">— V</span></div>
  <img id="v" class="cam" alt="Canli Kamera">
  <div id="brk" class="warn">Acil Engel Freni Devrede</div>
  <div class="card">
    <div class="dpad">
      <button class="up" data-d="f">▲</button>
      <button class="lt" data-d="l">◄</button>
      <button class="ct stop" id="st">DUR</button>
      <button class="rt" data-d="r">►</button>
      <button class="dn" data-d="b">▼</button>
    </div>
    <div class="row"><span>Hız</span><input id="sp" type="range" min="90" max="220" step="5" value="130"><span id="spv">130</span></div>
  </div>
  <div class="card">
    <div class="row"><span>Pan</span><input id="pan" type="range" min="45" max="135" value="90"><span id="panv">90°</span></div>
    <div class="row"><span>Tilt</span><input id="tilt" type="range" min="55" max="120" value="90"><span id="tiltv">90°</span></div>
    <div class="row">
      <button id="ctr" style="padding:7px 12px">90° Ortala</button>
      <button id="ov" style="padding:7px 12px">Freni Yok Say: KAPALI</button>
    </div>
    <div class="row" id="us" style="color:#94a3b8">Ön-Sol: — | Ön-Sağ: — | Arka: —</div>
  </div>
</div>
<script>
const $=i=>document.getElementById(i);
$('v').src=`http://${location.hostname}:81/stream`;
let spd=130,bo=false,dir=null,tm=null;
const drv=(l,r,d)=>fetch(`/api/drive?l=${l}&r=${r}&d=${d}`).catch(()=>{});
const map={f:()=>[spd,spd],b:()=>[-spd,-spd],l:()=>[-spd,spd],r:()=>[spd,-spd]};
function go(d){if(dir===d)return;halt(false);dir=d;const[l,r]=map[d]();drv(l,r,450);tm=setInterval(()=>{const[a,b]=map[d]();drv(a,b,450);},220);}
function halt(s=true){if(tm){clearInterval(tm);tm=null;}dir=null;if(s)drv(0,0,0);}
document.querySelectorAll('[data-d]').forEach(b=>{
  b.onpointerdown=e=>{e.preventDefault();b.setPointerCapture?.(e.pointerId);go(b.dataset.d);};
  b.onpointerup=b.onpointercancel=b.onlostpointercapture=()=>halt(true);
});
window.addEventListener('blur',()=>halt(true));
document.addEventListener('visibilitychange',()=>{if(document.hidden)halt(true);});
$('st').onclick=()=>halt(true);
$('sp').oninput=e=>{spd=+e.target.value;$('spv').textContent=spd;};
const sendS=()=>fetch(`/api/servo?p=${$('pan').value}&t=${$('tilt').value}`).catch(()=>{});
$('pan').oninput=()=>{$('panv').textContent=$('pan').value+'°';sendS();};
$('tilt').oninput=()=>{$('tiltv').textContent=$('tilt').value+'°';sendS();};
$('ctr').onclick=()=>{$('pan').value=90;$('tilt').value=90;$('panv').textContent='90°';$('tiltv').textContent='90°';sendS();};
$('ov').onclick=()=>{bo=!bo;$('ov').textContent='Freni Yok Say: '+(bo?'AÇIK':'KAPALI');fetch(`/api/mode?bo=${bo?1:0}`).catch(()=>{});};
setInterval(async()=>{
  try{
    const r=await fetch('/api/status');const d=await r.json();
    $('bat').textContent=d.v_bat>0.5?d.v_bat.toFixed(2)+' V'+(d.charging?' ⚡':''):'— V';
    $('brk').style.display=d.brake_active?'block':'none';
    const f=v=>v>=0?v.toFixed(1)+'cm':'—';
    $('us').textContent=`Ön-Sol: ${f(d.dist_fl)} | Ön-Sağ: ${f(d.dist_fr)} | Arka: ${f(d.dist_rear)}`;
  }catch{}
},300);
</script>
</body>
</html>)rawliteral";

bool getQueryInt(httpd_req_t* req, const char* key, int& outVal) {
  char query[128] = {};
  if (httpd_req_get_url_query_str(req, query, sizeof(query)) != ESP_OK) {
    return false;
  }
  char valBuf[24] = {};
  if (httpd_query_key_value(query, key, valBuf, sizeof(valBuf)) != ESP_OK) {
    return false;
  }
  outVal = atoi(valBuf);
  return true;
}

esp_err_t handleIndex(httpd_req_t* req) {
  httpd_resp_set_type(req, "text/html; charset=utf-8");
  httpd_resp_set_hdr(req, "Cache-Control", "no-store");
  return httpd_resp_send(req, kSoftApHtml, HTTPD_RESP_USE_STRLEN);
}

esp_err_t handleStatus(httpd_req_t* req) {
  if (!g_apState) {
    return httpd_resp_send_500(req);
  }
  g_apState->onHeartbeat();

  JsonDocument doc;
  doc["dist_fl"]         = g_apState->distFL();
  doc["dist_fr"]         = g_apState->distFR();
  doc["dist_rear"]       = g_apState->distRear();
  doc["v_bat"]           = g_apState->batteryVoltage();
  doc["charging"]        = g_apState->isCharging();
  doc["brake_active"]    = g_apState->brakeActive();
  doc["pan_angle"]       = g_apState->panAngle();
  doc["tilt_angle"]      = g_apState->tiltAngle();
  doc["failsafe_active"] = g_apState->failsafeActive();

  String out;
  serializeJson(doc, out);
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Cache-Control", "no-store");
  return httpd_resp_send(req, out.c_str(), out.length());
}

esp_err_t handleDrive(httpd_req_t* req) {
  if (!g_apState) return httpd_resp_send_500(req);
  int l = 0, r = 0, d = 450;
  getQueryInt(req, "l", l);
  getQueryInt(req, "r", r);
  getQueryInt(req, "d", d);
  g_apState->onHeartbeat();
  g_apState->applyDrive(l, r, static_cast<uint32_t>(d < 0 ? 0 : d));
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_sendstr(req, "{\"ok\":true}");
}

esp_err_t handleServo(httpd_req_t* req) {
  if (!g_apState) return httpd_resp_send_500(req);
  int p = Pins::SERVO_PAN_CENTER_DEG;
  int t = Pins::SERVO_TILT_CENTER_DEG;
  getQueryInt(req, "p", p);
  getQueryInt(req, "t", t);
  g_apState->onHeartbeat();
  g_apState->applyServo(p, t);
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_sendstr(req, "{\"ok\":true}");
}

esp_err_t handleMode(httpd_req_t* req) {
  if (!g_apState) return httpd_resp_send_500(req);
  int bo = 0;
  getQueryInt(req, "bo", bo);
  g_apState->onHeartbeat();
  g_apState->applyMode(bo != 0, false, true);
  httpd_resp_set_type(req, "application/json");
  return httpd_resp_sendstr(req, "{\"ok\":true}");
}

esp_err_t handleStream(httpd_req_t* req) {
  if (!g_apCamera) return httpd_resp_send_500(req);
  static const char* kStreamContentType = "multipart/x-mixed-replace;boundary=porsukap";
  static const char* kStreamBoundary    = "\r\n--porsukap\r\n";
  static const char* kStreamPart        = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

  esp_err_t res = httpd_resp_set_type(req, kStreamContentType);
  if (res != ESP_OK) return res;
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");

  char partBuf[96];
  while (true) {
    camera_fb_t* fb = g_apCamera->capture();
    if (!fb) {
      delay(30);
      continue;
    }
    res = httpd_resp_send_chunk(req, kStreamBoundary, strlen(kStreamBoundary));
    if (res == ESP_OK) {
      int hlen = snprintf(partBuf, sizeof(partBuf), kStreamPart, static_cast<unsigned>(fb->len));
      res = httpd_resp_send_chunk(req, partBuf, hlen);
    }
    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(req, reinterpret_cast<const char*>(fb->buf), fb->len);
    }
    g_apCamera->release(fb);
    if (res != ESP_OK) {
      break;
    }
    delay(RobotConfig::FRAME_INTERVAL_MS);
  }
  return res;
}

}  // namespace

bool SoftApServer::begin(CameraModule* camera, RobotState* state) {
  g_apCamera = camera;
  g_apState  = state;

  WiFi.disconnect(true, true);
  WiFi.mode(WIFI_AP);
  WiFi.setSleep(false);
  esp_wifi_set_ps(WIFI_PS_NONE);
  if (!WiFi.softAP(RobotConfig::SOFTAP_SSID, RobotConfig::SOFTAP_PASSWORD)) {
    Serial.println("[SOFTAP HATA] Erişim noktasi baslatilamadi!");
    return false;
  }

  // Kontrol sunucusu (Port 80)
  httpd_config_t ctrlCfg = HTTPD_DEFAULT_CONFIG();
  ctrlCfg.server_port      = RobotConfig::SOFTAP_HTTP_PORT;
  ctrlCfg.ctrl_port        = 32768;
  ctrlCfg.max_uri_handlers = 8;

  if (httpd_start(&controlServer_, &ctrlCfg) != ESP_OK) {
    Serial.println("[SOFTAP HATA] Port 80 HTTP sunucu baslatilamadi!");
    return false;
  }

  const httpd_uri_t uris[] = {
      {"/", HTTP_GET, handleIndex, nullptr},
      {"/api/status", HTTP_GET, handleStatus, nullptr},
      {"/api/drive", HTTP_GET, handleDrive, nullptr},
      {"/api/servo", HTTP_GET, handleServo, nullptr},
      {"/api/mode", HTTP_GET, handleMode, nullptr},
  };
  for (const auto& u : uris) {
    httpd_register_uri_handler(controlServer_, &u);
  }

  // Bagimsiz MJPEG yayin sunucusu (Port 81)
  httpd_config_t streamCfg = HTTPD_DEFAULT_CONFIG();
  streamCfg.server_port      = RobotConfig::SOFTAP_STREAM_PORT;
  streamCfg.ctrl_port        = 32769;
  streamCfg.max_uri_handlers = 2;

  if (httpd_start(&streamServer_, &streamCfg) == ESP_OK) {
    const httpd_uri_t streamUri = {"/stream", HTTP_GET, handleStream, nullptr};
    httpd_register_uri_handler(streamServer_, &streamUri);
  }

  running_ = true;
  Serial.println("======================================================");
  Serial.println(" [MOD 0 - SOFTAP KURTARICI MOD AKTIF]");
  Serial.printf(" Wi-Fi Agi : %s  (Sifre: %s)\n",
                RobotConfig::SOFTAP_SSID, RobotConfig::SOFTAP_PASSWORD);
  Serial.printf(" Adres     : http://%s\n", WiFi.softAPIP().toString().c_str());
  Serial.println("======================================================");
  return true;
}

void SoftApServer::stop() {
  if (streamServer_) {
    httpd_stop(streamServer_);
    streamServer_ = nullptr;
  }
  if (controlServer_) {
    httpd_stop(controlServer_);
    controlServer_ = nullptr;
  }
  running_ = false;
}
