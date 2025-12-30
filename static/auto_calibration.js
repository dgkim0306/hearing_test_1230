// dBFS 기준 주파수별 보정. 진행 로그를 오버레이로 표시.
// 실패(insufficient) 시 즉시 다음 주파수로 진행.
// 로컬스토리지 + /save_log 로컬 서버 저장(다운로드 창 없음).

(() => {
  const frequencies = [250, 500, 1000, 2000, 4000, 8000];
  const maxGain = 20.0;
  const minGain = 0.01;
  const step = 0.02;
  const perFreqIters = 400;
  const sleepMs = 20;
  const rmsFloor = 1e-6;
  const successMargin = 1.0;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function ensureOverlay() {
    let wrap = document.getElementById('calib-overlay');
    if (wrap) return wrap;
    wrap = document.createElement('div');
    wrap.id = 'calib-overlay';
    Object.assign(wrap.style, {
      position: 'fixed', right: '12px', bottom: '12px', width: '420px',
      maxHeight: '60vh', zIndex: '999999', background: 'rgba(12,12,12,0.95)',
      color: '#e6e6e6', border: '1px solid #2a2a2a', borderRadius: '8px',
      boxShadow: '0 6px 20px rgba(0,0,0,.35)', font: '12px/1.5 system-ui',
      overflow: 'hidden'
    });
    const header = document.createElement('div');
    Object.assign(header.style, { display: 'flex', justifyContent: 'space-between', padding: '8px 10px', background: '#181818', borderBottom: '1px solid #2a2a2a' });
    header.innerHTML = '<strong>Calibration</strong><span id="calib-status" style="color:#9aa0a6">running</span>';
    const body = document.createElement('div');
    Object.assign(body.style, { padding: '8px' });
    const log = document.createElement('pre');
    log.id = 'calib-progress';
    Object.assign(log.style, { margin: 0, background: '#0b0b0b', color: '#00d700', padding: '8px', whiteSpace: 'pre-wrap', border: '1px solid #222', borderRadius: '6px', maxHeight: '220px', overflow: 'auto' });
    body.appendChild(log);
    wrap.appendChild(header);
    wrap.appendChild(body);
    document.body.appendChild(wrap);
    return wrap;
  }
  function logLine(text) {
    ensureOverlay();
    const el = document.getElementById('calib-progress');
    const t = new Date().toLocaleTimeString();
    el.textContent += `[${t}] ${text}\n`;
    el.scrollTop = el.scrollHeight;
    try { console.log(text); } catch (_) {}
  }
  function setStatus(text) {
    const st = document.getElementById('calib-status');
    if (st) st.textContent = text;
  }

  async function measureDb(analyser, floatBuf) {
    analyser.getFloatTimeDomainData(floatBuf);
    let sum = 0;
    for (let i = 0; i < floatBuf.length; i++) sum += floatBuf[i] * floatBuf[i];
    const rms = Math.sqrt(sum / floatBuf.length);
    const safeRms = Math.max(rms, rmsFloor);
    return 20 * Math.log10(safeRms);
  }

  async function autoCalibrateVolume(targetDb = -20, progressCallback) {
    targetDb = Math.min(-6, Math.max(-60, targetDb));

    ensureOverlay();
    document.getElementById('calib-progress').textContent = '';
    setStatus('running');

    const envMeta = {
      ua: navigator.userAgent,
      lang: navigator.language,
      platform: navigator.platform,
      screen: { w: window.screen?.width, h: window.screen?.height, dpr: window.devicePixelRatio },
      ts: new Date().toISOString(),
    };

    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const audioCtx = new AudioCtx();
    await audioCtx.resume();

    const osc = audioCtx.createOscillator();
    const gainNode = audioCtx.createGain();
    osc.type = 'sine';
    gainNode.gain.value = 1.0;
    osc.connect(gainNode).connect(audioCtx.destination);
    osc.start();

    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      alert('마이크 권한이 필요합니다.');
      throw e;
    }
    const micSource = audioCtx.createMediaStreamSource(stream);
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 2048;
    micSource.connect(analyser);
    const floatBuf = new Float32Array(analyser.fftSize);

    const correctionResults = {};
    let overallCalibrated = true;

    const emit = (msg) => {
      if (typeof progressCallback === 'function') {
        try { progressCallback(msg); } catch (_) {}
      }
      logLine(msg);
    };

    for (const freq of frequencies) {
      let currentGain = 2.0;
      osc.frequency.value = freq;
      gainNode.gain.value = currentGain;

      emit(`[${freq} Hz] start, target ${targetDb} dBFS`);

      for (let iter = 0; iter < perFreqIters; iter++) {
        const measuredDb = await measureDb(analyser, floatBuf);
        emit(`freq ${freq}Hz | ${measuredDb.toFixed(1)} dBFS -> target ${targetDb} | gain ${currentGain.toFixed(3)}`);

        if (Number.isFinite(measuredDb) && Math.abs(measuredDb - targetDb) <= successMargin) {
          correctionResults[freq] = { measured: measuredDb, gain: currentGain, status: 'ok' };
          emit(`[${freq} Hz] success: ${measuredDb.toFixed(1)} dBFS @ gain ${currentGain.toFixed(3)}`);
          break;
        }

        if (measuredDb < targetDb) currentGain = Math.min(maxGain, currentGain + step);
        else currentGain = Math.max(minGain, currentGain - step);
        gainNode.gain.value = currentGain;

        if (currentGain >= maxGain || currentGain <= minGain) {
          correctionResults[freq] = { measured: measuredDb, gain: currentGain, status: 'insufficient' };
          overallCalibrated = false;
          emit(`[${freq} Hz] insufficient: ${measuredDb.toFixed(1)} dBFS @ gain ${currentGain.toFixed(3)} (hit bound)`);
          break;
        }
        await sleep(sleepMs);
      }

      if (!correctionResults[freq]) {
        const measuredDb = await measureDb(analyser, floatBuf);
        correctionResults[freq] = { measured: measuredDb, gain: gainNode.gain.value, status: 'insufficient' };
        overallCalibrated = false;
        emit(`[${freq} Hz] insufficient (timeout): ${measuredDb.toFixed(1)} dBFS @ gain ${gainNode.gain.value.toFixed(3)}`);
      }
    }

    osc.stop();
    stream.getTracks().forEach((t) => t.stop());

    // per-frequency 게인 맵만 따로 저장
    try {
      const gainMap = {};
      Object.entries(correctionResults).forEach(([k, v]) => {
        if (Number.isFinite(v.gain)) gainMap[k] = v.gain;
      });
      localStorage.setItem('pta_calibrated_gain_map', JSON.stringify({ gains: gainMap, targetDb }));
    } catch (e) {
      emit('localStorage 저장 실패(무시): ' + (e?.message || e));
    }

    setStatus(overallCalibrated ? 'done' : 'done (with insufficient)');

    // 전체 payload 구성
    const payload = {
      kind: 'calibration',
      timestamp: new Date().toISOString(),
      env: envMeta,
      targetDb,
      overallCalibrated,
      correctionResults
    };

    // 1) 로컬스토리지에 전체 payload 저장
    try {
      localStorage.setItem('pta_calibration_last', JSON.stringify(payload));
    } catch (e) {
      emit('localStorage 전체 저장 실패(무시): ' + (e?.message || e));
    }

    // 2) 로컬 서버(/save_log)로 전송 → PC 디스크에 바로 저장됨(다운로드 알림 없음)
    try {
      await sendLog(payload);
    } catch (e) {
      logLine('save_log 전송 실패(무시): ' + (e?.message || e));
    }

    return { correctionResults, targetDb, overallCalibrated };
  }

  window.autoCalibrateVolume = autoCalibrateVolume;
})();