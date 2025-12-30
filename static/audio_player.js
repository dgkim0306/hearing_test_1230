// 싱글톤 AudioContext 재사용
let sharedAudioContext = null;

function getAudioContext() {
  if (!sharedAudioContext) {
    const AC = window.AudioContext || window.webkitAudioContext;
    sharedAudioContext = new AC();
  }
  return sharedAudioContext;
}

// 클라이언트 측 재생: 헤드룸(-6 dB), 상한 완화(기본 6배), 5ms 페이드 인/아웃
function playSyllableClientSide(syllableUrl, db, calibrated = 1) {
  const headroomDb = -6;   // 너무 큰 감소를 두지 않음
  const maxGain = 6.0;     // 과증폭 방지용 상한(필요시 4~8 사이로 조정)
  const linearGain = Math.pow(10, (db + headroomDb) / 20) * calibrated;
  const gainValue = Math.min(linearGain, maxGain);

  const audioContext = getAudioContext();

  fetch(syllableUrl)
    .then((response) => response.arrayBuffer())
    .then((arrayBuffer) => audioContext.decodeAudioData(arrayBuffer))
    .then((audioBuffer) => {
      const source = audioContext.createBufferSource();
      source.buffer = audioBuffer;

      const gainNode = audioContext.createGain();
      const now = audioContext.currentTime;
      const fade = 0.005; // 5ms

      gainNode.gain.setValueAtTime(0, now);
      gainNode.gain.linearRampToValueAtTime(gainValue, now + fade);
      gainNode.gain.setValueAtTime(gainValue, now + audioBuffer.duration - fade);
      gainNode.gain.linearRampToValueAtTime(0, now + audioBuffer.duration);

      source.connect(gainNode).connect(audioContext.destination);
      source.start(now);
    })
    .catch((e) => console.error("Error during client-side audio playback:", e));
}