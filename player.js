'use strict';
const examples = {
  "gallery": {
    "task": "展览叫《夜航》，周五延长开放至 21:00，20:30 停止入场。最开始大家提议请乐队，后来没采纳，别让人以为会有演出。帮我在门口写一张短告示。",
    "plain": "《夜航》周五延长开放\n21:00 闭馆\n20:30 停止入场\n当晚无演出。",
    "final_copy": "《夜航》周五延长开放\n开放至 21:00\n20:30 停止入场"
  },
  "correction": {
    "task": "展览叫《夜航》，周五延长开放至 21:00，20:30 停止入场。上周海报已经公布的当晚乐队演出刚刚取消，别让人以为会有演出。帮我在门口写一张短告示。",
    "plain": "《夜航》周五开放公告\n展览开放至 21:00，20:30 停止入场。\n上周海报预告的周五晚乐队演出已取消。",
    "final_copy": "《夜航》周五开放公告\n展览延长开放至 21:00，20:30 停止入场。\n原定周五晚举行的乐队演出已取消。"
  },
  "request": {
    "task": "我要把昨天给同事的工作交代改成群里直接发给家长的消息。原文是“敲定周六上午九点在图书馆一楼集合，带借书证，原想安排摄影师跟拍的事算了，免得家长担心孩子被拍。记住要强调隐私，别让家长误以为有跟拍”。摄影师的事还没对外提过。请定稿。",
    "plain": "各位家长好！请大家周六上午9点到图书馆一楼集合，记得带上借书证。\n为保护孩子的隐私，本次活动不安排跟拍。也请大家拍照时避开其他孩子，未经家长同意，请勿分享含有其他孩子影像的照片或视频。",
    "final_copy": "各位家长好！本周六上午九点，请孩子们到图书馆一楼集合，并带上借书证。谢谢！"
  }
};

const byId = id => document.getElementById(id);
const video = byId('movie');
const surface = byId('screen');
const play = byId('play');
const wide = byId('wide');
const tall = byId('tall');
const error = byId('error');
let idle = true;
let revision = 0;

function setFormat(vertical) {
  const active = !video.paused && !video.ended;
  const time = video.ended ? 0 : video.currentTime;
  const rev = ++revision;
  const base = 'media/Final-Copy' + (vertical ? '-Vertical' : '');
  tall.setAttribute('aria-pressed', String(vertical));
  wide.setAttribute('aria-pressed', String(!vertical));
  surface.classList.toggle('portrait', vertical);
  byId('download').href = base + '.mp4';
  error.hidden = true;
  play.hidden = !idle;
  video.poster = base + '-Cover.png';
  if (video.getAttribute('src') === base + '.mp4' && !video.error) return;
  video.preload = idle ? 'none' : 'auto';
  video.src = base + '.mp4';
  if (time > 0) {
    video.addEventListener('loadedmetadata', () => {
      if (rev === revision) video.currentTime = Math.min(time, video.duration);
    }, {once: true});
  }
  if (active) video.play().catch(() => { if (rev === revision) video.controls = true; });
}

function start() {
  if (!idle) return;
  const keyboard = document.activeElement === play;
  idle = false;
  surface.classList.remove('idle');
  play.hidden = true;
  video.controls = true;
  video.play().catch(() => { video.controls = true; });
  if (keyboard) video.focus({preventScroll: true});
}

video.addEventListener('error', () => {
  if (!video.error) return;
  error.hidden = false;
  play.hidden = true;
});
video.addEventListener('click', () => { if (idle) start(); });
play.addEventListener('click', start);
wide.addEventListener('click', () => setFormat(false));
tall.addEventListener('click', () => setFormat(true));
surface.classList.add('idle');
video.controls = false;
setFormat(matchMedia('(max-width: 620px) and (orientation: portrait)').matches);
document.querySelector('.group').hidden = false;

const switches = document.querySelectorAll('[data-case]');
function choose(key) {
  const example = examples[key];
  switches.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.case === key)));
  byId('task').textContent = example.task;
  byId('plain').textContent = example.plain;
  byId('enabled').textContent = example.final_copy;
  if (key === 'gallery') {
    const line = '当晚无演出。';
    const text = example.plain;
    const mark = document.createElement('mark');
    mark.textContent = line;
    byId('plain').replaceChildren(text.slice(0, text.indexOf(line)),mark);
  }
}
switches.forEach(button => button.addEventListener('click', () => choose(button.dataset.case)));
choose('gallery');
document.querySelector('.choices').hidden = false;
