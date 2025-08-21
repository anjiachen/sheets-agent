const chatEl = document.getElementById('chat');
const formEl = document.getElementById('form');
const inputEl = document.getElementById('input');

function addBubble(role, text) {
  const div = document.createElement('div');
  div.className = `bubble ${role}`;
  div.textContent = text;
  chatEl.appendChild(div);
  chatEl.scrollTop = chatEl.scrollHeight;
}

formEl.addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = (inputEl.value && inputEl.value.trim()) || inputEl.getAttribute('placeholder') || '';
  if (!text) return;
  addBubble('user', text);
  inputEl.value = '';
  const loadingId = `loading-${Date.now()}`;
  const loading = document.createElement('div');
  loading.className = 'bubble assistant loading';
  loading.id = loadingId;
  loading.textContent = 'Thinking…';
  chatEl.appendChild(loading);
  chatEl.scrollTop = chatEl.scrollHeight;

  try {
    const res = await fetch('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text }),
    });
    const data = await res.json();
    loading.remove();
    if (data && data.reply) {
      addBubble('assistant', data.reply);
    } else if (data && data.error) {
      addBubble('assistant', `Error: ${data.error}`);
    } else {
      addBubble('assistant', 'No valid reply received.');
    }
  } catch (err) {
    loading.remove();
    addBubble('assistant', `Request failed: ${err.message}`);
  }
});


