const socket = io();

let uploadedPath = null;

socket.on('connect', () => console.log('socket connected'));
socket.on('hello', d => console.log('server:', d));

socket.on('printer_msg', d => {
  appendConsole(d.msg);
});

socket.on('printer_status', d => {
  if (d.temperature) {
    document.getElementById('hotend').textContent = 'Hotend: ' + (d.temperature.T ? d.temperature.T.toFixed(1) : 0) + ' °C';
    document.getElementById('bed').textContent = 'Bed: ' + (d.temperature.B ? d.temperature.B.toFixed(1) : 0) + ' °C';
  }
  const progressBar = document.getElementById('progress-bar');
  const pct = d.total_lines > 0 ? Math.round((d.sent_lines / d.total_lines) * 100) : 0;
  progressBar.style.width = pct + '%';
  progressBar.textContent = pct + '%';
  document.getElementById('status').textContent = d.running ? 'Connected/Printing' : 'Idle';
});

socket.on('connect_response', d => {
  appendConsole('Connect: ' + JSON.stringify(d));
  const light = document.getElementById('connection-light');
  const text = document.getElementById('connection-text');
  if (d.ok) {
    light.className = 'status-light connected';
    text.textContent = 'Connected';
  } else {
    light.className = 'status-light disconnected';
    text.textContent = 'Disconnected';
  }
});

socket.on('disconnect_response', d => {
  const light = document.getElementById('connection-light');
  const text = document.getElementById('connection-text');
  light.className = 'status-light disconnected';
  text.textContent = 'Disconnected';
});
socket.on('sd_list', d => {
  const select = document.getElementById('sd-files');
  select.innerHTML = '';
  // Sort files alphabetically and filter .GCO files
  const gcodeFiles = d.files.filter(f => f.toUpperCase().endsWith('.GCO')).sort();
  gcodeFiles.forEach(f => {
    const option = document.createElement('option');
    option.value = f;
    // Show full filename
    option.textContent = f;
    select.appendChild(option);
  });
});

function appendConsole(line) {
  const ta = document.getElementById('console-text');
  ta.value += line + '\n';
  ta.scrollTop = ta.scrollHeight;
}

// Tab switching
document.querySelectorAll('.tab-btn').forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById(btn.dataset.tab).classList.add('active');
  };
});

// Connection
document.getElementById('connect').onclick = () => {
  const port = document.getElementById('port').value;
  socket.emit('connect_printer', { port });
};

document.getElementById('disconnect').onclick = () => {
  socket.emit('disconnect_printer');
};

document.getElementById('home').onclick = () => {
  socket.emit('send_cmd', { cmd: 'G28' });
};

document.getElementById('estop').onclick = () => {
  socket.emit('emergency_stop');
};

// Jog
document.querySelectorAll('#jog-grid button').forEach(btn => {
  btn.onclick = () => {
    socket.emit('send_cmd', { cmd: btn.dataset.cmd });
    // Visual feedback
    btn.style.transform = 'scale(0.95)';
    setTimeout(() => btn.style.transform = '', 150);
  };
});

// Temperature
document.getElementById('set-hotend').onclick = () => {
  const temp = document.getElementById('hotend-set').value;
  socket.emit('send_cmd', { cmd: `M104 S${temp}` });
};

document.getElementById('set-bed').onclick = () => {
  const temp = document.getElementById('bed-set').value;
  socket.emit('send_cmd', { cmd: `M140 S${temp}` });
};

// Print
document.getElementById('upload').onclick = async () => {
  const f = document.getElementById('gcodefile').files[0];
  if (!f) return alert('Select a file');
  const fd = new FormData();
  fd.append('file', f);
  const res = await fetch('/upload', { method: 'POST', body: fd });
  const j = await res.json();
  if (j.ok) { uploadedPath = j.path; alert('Uploaded'); } else alert(j.msg || 'Upload failed');
};

document.getElementById('start').onclick = () => {
  if (!uploadedPath) return alert('Upload first');
  socket.emit('upload_and_start', { path: uploadedPath });
};

document.getElementById('pause').onclick = () => {
  socket.emit('send_cmd', { cmd: 'M25' }); // Pause SD print
};

document.getElementById('resume').onclick = () => {
  socket.emit('send_cmd', { cmd: 'M24' }); // Resume SD print
};

document.getElementById('stop').onclick = () => {
  socket.emit('stop_print');
};

document.getElementById('sd-refresh').onclick = () => {
  socket.emit('send_cmd', { cmd: 'M20' }); // List SD files
};

document.getElementById('sd-start').onclick = () => {
  const file = document.getElementById('sd-files').value;
  if (!file) return alert('Select a file');
  socket.emit('send_cmd', { cmd: `M23 ${file}` }); // Select file
  socket.emit('send_cmd', { cmd: 'M24' }); // Start print
};

// Settings
document.getElementById('pick-bg').onclick = () => {
  const color = document.getElementById('bg-color').value;
  document.body.style.backgroundColor = color;
};

document.getElementById('pick-tabs').onclick = () => {
  const color = document.getElementById('tabs-color').value;
  document.querySelectorAll('.tab-btn').forEach(btn => btn.style.backgroundColor = color);
};

document.getElementById('reset-theme').onclick = () => {
  document.body.style.backgroundColor = '#111';
  document.querySelectorAll('.tab-btn').forEach(btn => btn.style.backgroundColor = '');
};

// Console
document.getElementById('send').onclick = () => {
  const cmd = document.getElementById('cmd').value;
  if (!cmd) return;
  socket.emit('send_cmd', { cmd });
  document.getElementById('cmd').value = '';
};

document.getElementById('refresh-temp').onclick = () => {
  socket.emit('send_cmd', { cmd: 'M105' });
};
