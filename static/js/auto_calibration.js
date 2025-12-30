async function autoCalibrateVolume(targetDb = -20, progressCallback) {
    const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    await audioCtx.resume();

    // 주파수별 보정할 주파수 배열
    const frequencies = [250, 500, 1000, 2000, 4000, 8000];
    const oscillator = audioCtx.createOscillator();
    const gainNode = audioCtx.createGain();
    
    oscillator.type = 'sine';
    gainNode.gain.value = 1;  // 시스템 볼륨은 고정되어 있지만, `GainNode`로 보정됨

    oscillator.connect(gainNode).connect(audioCtx.destination);
    oscillator.start();

    // 마이크 입력 연결
    let stream;
    try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
        alert("마이크 권한이 필요합니다!");
        throw new Error("마이크 권한이 필요합니다!");
    }

    const micSource = audioCtx.createMediaStreamSource(stream);
    const analyser = audioCtx.createAnalyser();
    micSource.connect(analyser);
    const bufferLength = analyser.fftSize;
    const dataArray = new Float32Array(bufferLength);

    // 주파수별로 보정
    let calibrated = false;
    let measuredDb = null;
    let finalGain = gainNode.gain.value;
    const step = 0.01;
    const maxIter = 100;
    let cnt = 0;

    for (let i = 0; i < frequencies.length; i++) {
        const freq = frequencies[i];
        oscillator.frequency.value = freq;

        while (!calibrated && cnt < maxIter) {
            analyser.getFloatTimeDomainData(dataArray);
            let sumSquares = 0;
            for (let i = 0; i < dataArray.length; i++) {
                sumSquares += dataArray[i] ** 2;
            }
            const rms = Math.sqrt(sumSquares / dataArray.length);
            measuredDb = 20 * Math.log10(rms + 1e-10);

            // 진행상황 표시 (콜백)
            if (progressCallback) {
                progressCallback(`현재 측정값: ${measuredDb.toFixed(1)} dBFS / 목표: ${targetDb} dBFS`);
            }

            if (Math.abs(measuredDb - targetDb) < 1) {
                calibrated = true;
            } else if (measuredDb < targetDb) {
                gainNode.gain.value += step;
            } else {
                gainNode.gain.value -= step;
            }
            finalGain = gainNode.gain.value;
            cnt += 1;
            await new Promise(r => setTimeout(r, 150));
        }
    }

    oscillator.stop();

    // 서버에 결과 전송
    await fetch('/auto_calibrate_volume', {
        method: "POST",
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            user: 'dgkim0306',
            measured_db: measuredDb,
            target_db: targetDb,
            final_gain: finalGain,
            calibrated: calibrated,
            timestamp: new Date().toISOString()
        })
    });

    if (!calibrated) {
        throw new Error("캘리브레이션 실패(음압 측정 불가)");
    }

    // ⬇️ 보정값 저장
    localStorage.setItem('pta_calibrated_gain', finalGain);

    return { measuredDb, finalGain, calibrated };
}
