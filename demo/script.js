document.addEventListener('DOMContentLoaded', () => {
    // DOM Element References
    const textInput = document.getElementById('text-input');
    const voiceSelect = document.getElementById('voice-select');
    const formatSelect = document.getElementById('format-select');
    
    const speedRange = document.getElementById('speed-range');
    const speedVal = document.getElementById('speed-val');
    const pitchRange = document.getElementById('pitch-range');
    const pitchVal = document.getElementById('pitch-val');
    
    const btnGenerate = document.getElementById('btn-generate');
    const btnStream = document.getElementById('btn-stream');
    const spinnerGen = document.getElementById('spinner-gen');
    const spinnerStream = document.getElementById('spinner-stream');
    
    const statusBox = document.getElementById('status-box');
    const audioPlayer = document.getElementById('audio-player');
    
    const metricRtf = document.getElementById('metric-rtf');
    const metricGenMs = document.getElementById('metric-gen-ms');
    const metricCache = document.getElementById('metric-cache');

    // Default text prefill
    textInput.value = "Xin chào, đây là dự án kiểm thử hệ thống tổng hợp giọng nói chất lượng cao Supertonic.";

    // Sync sliders values
    speedRange.addEventListener('input', (e) => {
        speedVal.textContent = parseFloat(e.target.value).toFixed(1) + 'x';
    });

    pitchRange.addEventListener('input', (e) => {
        pitchVal.textContent = parseFloat(e.target.value).toFixed(1) + 'x';
    });

    // Helper functions
    function showStatus(message, type = 'info') {
        statusBox.textContent = message;
        statusBox.className = 'status-message ' + type;
    }

    function clearStatus() {
        statusBox.textContent = '';
        statusBox.className = 'status-message';
    }

    function setLoading(isGenLoading, isStreamLoading) {
        if (isGenLoading) {
            btnGenerate.disabled = true;
            spinnerGen.style.display = 'block';
        } else {
            btnGenerate.disabled = false;
            spinnerGen.style.display = 'none';
        }

        if (isStreamLoading) {
            btnStream.disabled = true;
            spinnerStream.style.display = 'block';
        } else {
            btnStream.disabled = false;
            spinnerStream.style.display = 'none';
        }
    }

    function resetMetrics() {
        metricRtf.textContent = '-';
        metricGenMs.textContent = '-';
        metricCache.textContent = '-';
        metricCache.className = 'metric-value';
    }

    // 1. Generate API call (POST /tts)
    btnGenerate.addEventListener('click', async () => {
        const text = textInput.value.trim();
        if (!text) {
            showStatus('Vui lòng nhập văn bản cần chuyển đổi.', 'error');
            return;
        }

        clearStatus();
        resetMetrics();
        setLoading(true, false);
        audioPlayer.pause();
        audioPlayer.src = '';

        const payload = {
            text: text,
            voice_id: voiceSelect.value,
            speed: parseFloat(speedRange.value),
            pitch: parseFloat(pitchRange.value),
            output_format: formatSelect.value
        };

        const startTime = performance.now();

        try {
            const response = await fetch('/tts', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(payload)
            });

            if (!response.ok) {
                const errData = await response.json();
                throw new Error(errData.detail || `Server error: ${response.status}`);
            }

            const data = await response.json();
            const totalClientMs = (performance.now() - startTime).toFixed(0);

            // Update Audio Player
            audioPlayer.src = data.audio_url;
            audioPlayer.load();
            audioPlayer.play().catch(e => console.log('Autoplay blocked:', e));

            // Update Metrics Dashboard
            metricRtf.textContent = data.rtf.toFixed(4);
            metricGenMs.textContent = `${data.gen_ms.toFixed(0)} ms (Tổng client: ${totalClientMs} ms)`;
            
            if (data.cache_hit) {
                metricCache.textContent = 'HIT';
                metricCache.className = 'metric-value hit-yes';
            } else {
                metricCache.textContent = 'MISS';
                metricCache.className = 'metric-value hit-no';
            }

            showStatus('Đã sinh âm thanh hoàn chỉnh thành công!', 'info');

        } catch (error) {
            console.error(error);
            showStatus(error.message, 'error');
        } finally {
            setLoading(false, false);
        }
    });

    // 2. Stream API call (POST /tts/stream)
    btnStream.addEventListener('click', async () => {
        const text = textInput.value.trim();
        if (!text) {
            showStatus('Vui lòng nhập văn bản cần chuyển đổi.', 'error');
            return;
        }

        clearStatus();
        resetMetrics();
        setLoading(false, true);
        audioPlayer.pause();

        // Phát NATIVE: gán thẳng URL stream vào <audio>, trình duyệt tự tải & decode MP3
        // dần -> nghe ngay khi chunk đầu tới, KHÔNG chờ tổng hợp xong toàn bộ.
        const params = new URLSearchParams({
            text: text,
            voice_id: voiceSelect.value,
            speed: speedRange.value,
            pitch: pitchRange.value,
        });
        const startTime = performance.now();

        metricRtf.textContent = 'N/A (Stream)';
        metricCache.textContent = 'STREAM';
        metricCache.className = 'metric-value hit-yes';
        showStatus('Đang tổng hợp & phát dần (stream)...', 'info');

        audioPlayer.src = '/tts/stream?' + params.toString();
        audioPlayer.load();

        // 'playing' = đã có audio và bắt đầu phát -> đo TTFB, tắt spinner
        audioPlayer.addEventListener('playing', () => {
            const ttfb = (performance.now() - startTime).toFixed(0);
            metricGenMs.textContent = `Bắt đầu phát sau: ${ttfb} ms`;
            showStatus(`Đang phát (bắt đầu sau ${ttfb} ms), phần còn lại tải dần...`, 'info');
            setLoading(false, false);
        }, { once: true });

        audioPlayer.addEventListener('ended', () => {
            showStatus('Hoàn tất phát stream!', 'info');
            setLoading(false, false);
        }, { once: true });

        audioPlayer.addEventListener('error', () => {
            showStatus('Lỗi khi phát stream. Hãy thử lại hoặc dùng nút "Tải file".', 'error');
            setLoading(false, false);
        }, { once: true });

        audioPlayer.play().catch(e => {
            console.log('Autoplay blocked:', e);
            showStatus('Trình duyệt chặn tự phát — hãy nhấn nút ▶ trên trình phát.', 'info');
            setLoading(false, false);
        });
    });
});
