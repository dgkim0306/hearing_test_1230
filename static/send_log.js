// 공통 저장 헬퍼: 결과 payload를 /save_log로 전송하여 PC 디스크에 JSON 저장
async function sendLog(payload) {
  try {
    const res = await fetch('/save_log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const out = await res.json();
    console.log('saved:', out);
  } catch (e) {
    console.error('save_log failed', e);
  }
}