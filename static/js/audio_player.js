// /static/js/audio_player.js
function playSyllableClientSide(syllableUrl, db) {
    // dB값을 게인 값으로 변환: gain = 10^(dB/20)
    const gainValue = Math.pow(10, db / 20);
    
    // AudioContext 생성 (브라우저 호환성 처리)
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    const audioContext = new AudioContext();
    
    // Fetch API를 사용하여 WAV 파일을 로드 및 디코딩
    fetch(syllableUrl)
      .then(response => response.arrayBuffer())
      .then(arrayBuffer => audioContext.decodeAudioData(arrayBuffer))
      .then(audioBuffer => {
        // AudioBufferSourceNode 생성 및 오디오 버퍼 할당
        const source = audioContext.createBufferSource();
        source.buffer = audioBuffer;
        
        // GainNode 생성 및 게인 값 적용
        const gainNode = audioContext.createGain();
        gainNode.gain.value = gainValue;
        
        // 노드 연결: source -> gainNode -> 오디오 출력
        source.connect(gainNode).connect(audioContext.destination);
        source.start(0);
      })
      .catch(e => console.error("Error during client-side audio playback:", e));
  }