// static/js/main.js
const chatWindow = document.getElementById('chat-window');
const userInput = document.getElementById('user-input');
const recommendationsSummary = document.getElementById('recommendations-summary');
const cardList = document.getElementById('card-list');

let sessionId = localStorage.getItem('creditCardAdvisorSessionId');
if (!sessionId) {
    sessionId = 'user_' + Date.now();
    localStorage.setItem('creditCardAdvisorSessionId', sessionId);
}

function appendMessage(sender, message) {
    const messageDiv = document.createElement('div');
    messageDiv.classList.add('message', sender);
    messageDiv.textContent = message;
    chatWindow.appendChild(messageDiv);
    chatWindow.scrollTop = chatWindow.scrollHeight; // Auto-scroll to bottom
}

async function sendMessage() {
    const message = userInput.value.trim();
    if (message === '') return;

    appendMessage('user', message);
    userInput.value = '';

    try {
        const response = await fetch('/chat', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ message: message, session_id: sessionId }),
        });
        const data = await response.json();
        appendMessage('assistant', data.response);

        if (data.recommendations && data.recommendations.length > 0) {
            displayRecommendations(data.recommendations);
        } else {
            recommendationsSummary.style.display = 'none'; // Hide if no recommendations
        }

    } catch (error) {
        console.error('Error sending message:', error);
        appendMessage('assistant', 'Sorry, I am having trouble connecting. Please try again.');
    }
}

function handleKeyPress(event) {
    if (event.key === 'Enter') {
        sendMessage();
    }
}

function sanitizeHttpUrl(rawUrl, fallback = '') {
    if (!rawUrl || typeof rawUrl !== 'string') return fallback;
    const trimmed = rawUrl.trim();
    if (trimmed === '#') return '#';
    try {
        const parsed = new URL(trimmed, window.location.origin);
        if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
            return parsed.href;
        }
    } catch (e) {}
    return fallback;
}

function displayRecommendations(cards) {
    chatWindow.style.display = 'none'; // Hide chat
    document.querySelector('.input-area').style.display = 'none'; // Hide input area
    recommendationsSummary.style.display = 'block'; // Show summary
    cardList.textContent = ''; // Clear previous recommendations

    cards.forEach(card => {
        const cardItem = document.createElement('div');
        cardItem.classList.add('card-item');

        const safeImgUrl = sanitizeHttpUrl(card.image_url, '');
        if (safeImgUrl) {
            const img = document.createElement('img');
            img.src = safeImgUrl;
            img.alt = card.card_name || 'Credit card';
            cardItem.appendChild(img);
        }

        const heading = document.createElement('h3');
        heading.textContent = card.card_name || '';
        cardItem.appendChild(heading);

        const reasons = document.createElement('p');
        reasons.className = 'reasons';
        reasons.textContent = card.key_reasons || '';
        cardItem.appendChild(reasons);

        const rewardSim = document.createElement('p');
        rewardSim.className = 'reward-sim';
        rewardSim.textContent = card.reward_simulation || '';
        cardItem.appendChild(rewardSim);

        const link = document.createElement('a');
        link.href = sanitizeHttpUrl(card.affiliate_link, '#');
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = 'Apply Now';
        cardItem.appendChild(link);

        cardList.appendChild(cardItem);
    });
}

function restartFlow() {
    localStorage.removeItem('creditCardAdvisorSessionId'); // Clear session
    window.location.reload(); // Reload the page to restart the conversation 
}