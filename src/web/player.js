// Thin browser transport for absolute stereo PCM and a compact waveform.
export const clock = (value) => {
  const s = Math.max(0, Math.floor(value || 0));
  return [Math.floor(s / 60), s % 60].map((part) => String(part).padStart(2, "0")).join(":");
};

// Whether a song that should start by itself starts now, after one stretch of an audio
// event has been appended.
//
// Stored audio starts at once. A song being generated first sends a short packet (about
// 4.5 s) cut from its first window, and the rest of that window when the decoder has
// finished it. Starting on the short packet lets the playback reach the end of the first
// window before a slow machine has rendered the second one; starting when the first
// window is complete gives the second window that much more time. `windowDecoded` says
// that a decoder event has been seen for this song, `last` that the stretch just
// appended ends the event.
export const startsPlayback = (event, windowDecoded, last) =>
  Boolean(event.retained) || (windowDecoded && last);

export class AudioPlayer {
  constructor(canvas, onPosition) {
    this.canvas = canvas;
    this.onPosition = onPosition;
    this.data = [];
    this.peaks = [];
    this.position = 0;
    this.frontier = 0;
    this.cut = 0;
    this.state = "paused";
    this.finished = false;
    this.requested = false;
    this.playbackGain = 1;
    new ResizeObserver(() => this.draw()).observe(canvas);
  }
  async initialize() {
    if (!this.context) {
      this.context = new AudioContext({sampleRate: 48000});
      this.setup = this.context.audioWorklet.addModule("/worklet.js").then(() => {
        this.node = new AudioWorkletNode(this.context, "ace-stream-player", {outputChannelCount: [2]});
        const gain = this.context.createGain();
        gain.gain.value = this.playbackGain;
        // What is heard also goes to an analyser, for the visual pulse of the play bar.
        this.analyser = this.context.createAnalyser();
        this.analyser.fftSize = 1024;
        this.analyser.smoothingTimeConstant = 0.55;
        this.spectrum = new Uint8Array(this.analyser.frequencyBinCount);
        this.node.connect(gain);
        gain.connect(this.context.destination);
        gain.connect(this.analyser);
        this.node.port.onmessage = ({data}) => {
          this.state = data.state;
          this.position = data.position / 48000;
          if (data.state === "ended") this.requested = false;
          this.onPosition(data.state, this.position, this.frontier);
          this.draw();
        };
        this.data.forEach((chunk) => this.node.port.postMessage(chunk, [chunk.samples.buffer]));
        this.data = [];
        if (this.finished) this.node.port.postMessage({kind:"end"});
      });
    }
    // Resume synchronously from the click, before waiting for module loading.
    await Promise.all([this.context.resume(), this.setup]);
  }
  // Level of the lowest bands being played (about 45 to 190 Hz), 0..1.
  bass() {
    if (!this.analyser) return 0;
    this.analyser.getByteFrequencyData(this.spectrum);
    return (this.spectrum[1] + this.spectrum[2] + this.spectrum[3] + this.spectrum[4]) / (4 * 255);
  }
  async toggle() {
    await this.initialize();
    this.requested = !this.requested;
    if (this.requested && this.finished && this.position >= this.frontier) this.seek(0);
    this.node.port.postMessage({kind:"play", value:this.requested});
  }
  async replay() {
    await this.initialize();
    this.requested = true;
    this.seek(0);
    this.node.port.postMessage({kind:"play", value:true});
  }
  seek(seconds) {
    this.position = Math.max(0, Math.min(seconds, this.frontier));
    this.node?.port.postMessage({kind:"seek", position:Math.round(this.position * 48000)});
    this.onPosition(this.state, this.position, this.frontier);
    this.draw();
  }
  reset() {
    this.position = 0; this.frontier = 0; this.cut = 0; this.state = "paused"; this.requested = false;
    this.finished = false; this.data = []; this.peaks = [];
    this.node?.port.postMessage({kind:"reset"});
    this.draw();
  }
  append(start, end, samples) {
    if (start !== Math.round(this.frontier * 48000) || samples.length !== (end - start) * 2) {
      throw new Error("The audio samples are not continuous");
    }
    this.addPeaks(samples);
    const chunk = {kind:"chunk", start, end, samples};
    if (this.node) this.node.port.postMessage(chunk, [samples.buffer]); else this.data.push(chunk);
    this.frontier = end / 48000;
    this.draw();
  }
  addPeaks(samples) {
    for (let i = 0; i < samples.length; i += 960) {
      let peak = 0;
      for (let j = i; j < Math.min(i + 960, samples.length); j++) peak = Math.max(peak, Math.abs(samples[j]));
      this.peaks.push(peak);
    }
  }
  replaceRecording(chunks) {
    // Replace the buffered source atomically while retaining the playback and edit positions.
    this.peaks = [];
    for (const chunk of chunks) this.addPeaks(chunk.samples);
    if (this.node) {
      this.node.port.postMessage({kind:"recording", chunks}, chunks.map(chunk => chunk.samples.buffer));
    } else {
      this.data = chunks;
    }
    this.draw();
  }
  finish() { this.finished = true; this.node?.port.postMessage({kind:"end"}); }
  draw() {
    const canvas = this.canvas;
    const width = Math.round(canvas.clientWidth * devicePixelRatio);
    const height = Math.round(canvas.clientHeight * devicePixelRatio);
    if (width !== canvas.width || height !== canvas.height) { canvas.width = width; canvas.height = height; }
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0,0,width,height);
    const bars = Math.max(1, Math.floor(width / (3 * devicePixelRatio)));
    const duration = this.finished ? Math.max(1,this.frontier) : Math.max(10,this.frontier);
    for (let i = 0; i < bars; i++) {
      const a = Math.floor(i * duration * 100 / bars);
      const b = Math.max(a + 1, Math.floor((i + 1) * duration * 100 / bars));
      let peak = 0;
      for (let j = a; j < Math.min(b, this.peaks.length); j++) peak = Math.max(peak,this.peaks[j]);
      const h = Math.max(2,Math.min(height,peak * height * 1.3));
      ctx.fillStyle = i * duration / bars <= this.position ? "#f6f6f6" : "#3d3d3d";
      ctx.fillRect(i * width / bars, (height - h) / 2, Math.max(1, devicePixelRatio), h);
    }
    if (this.cut > 0 && this.cut <= this.frontier) {
      const x = Math.min(width - 1, this.cut / duration * width);
      ctx.fillStyle = "#2f5bff";
      ctx.fillRect(x, 0, Math.max(1,devicePixelRatio), height);
    }
  }
}
