document.addEventListener('DOMContentLoaded', () => {
    // ==========================================
    // 1. CARRUSEL DE PROMOCIONES
    // ==========================================
    const track = document.querySelector('.carousel-track');
    const nextButton = document.querySelector('.next-btn');
    const prevButton = document.querySelector('.prev-btn');

    if (track && nextButton && prevButton) {
        const slides = Array.from(track.children);
        let currentIndex = 0;
        let autoPlayInterval;

        const updateCarousel = (index) => {
            track.style.transform = `translateX(-${index * 100}%)`;
        };

        const moveToNextSlide = () => {
            currentIndex = (currentIndex === slides.length - 1) ? 0 : currentIndex + 1;
            updateCarousel(currentIndex);
        };

        const moveToPrevSlide = () => {
            currentIndex = (currentIndex === 0) ? slides.length - 1 : currentIndex - 1;
            updateCarousel(currentIndex);
        };

        const startAutoPlay = () => {
            if (slides.length > 1) {
                autoPlayInterval = setInterval(moveToNextSlide, 4000);
            }
        };
        
        const resetAutoPlay = () => {
            clearInterval(autoPlayInterval);
            startAutoPlay();
        };

        nextButton.addEventListener('click', () => {
            moveToNextSlide();
            resetAutoPlay();
        });

        prevButton.addEventListener('click', () => {
            moveToPrevSlide();
            resetAutoPlay();
        });

        startAutoPlay();
    }

    // ==========================================
    // 2. CHATBOT FLOTANTE MINIMIZABLE & GARZÓN IA
    // ==========================================
    const chatbot = document.getElementById('chatbot');
    const toggleBtn = document.getElementById('chatbotToggleBtn');
    const chatbotHeader = document.getElementById('chatbotHeader');
    const chatInput = document.querySelector('.chatbot-input input');
    const sendBtn = document.querySelector('.chatbot-input button');
    const chatBody = document.querySelector('.chatbot-body');

    if (chatbot && toggleBtn && chatbotHeader) {
        function toggleChatbot() {
            chatbot.classList.toggle('minimized');
            if (chatbot.classList.contains('minimized')) {
                toggleBtn.innerText = '▲';
                toggleBtn.title = 'Maximizar Chat';
            } else {
                toggleBtn.innerText = '−';
                toggleBtn.title = 'Minimizar Chat';
            }
        }

        toggleBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            toggleChatbot();
        });

        chatbotHeader.addEventListener('click', () => {
            if (chatbot.classList.contains('minimized')) {
                toggleChatbot();
            }
        });
    }

    if (!chatBody || !chatInput || !sendBtn) return;

    let historialChat = [];

    function obtenerCSRF() {
        const cookie = document.cookie.split(';').find(c => c.trim().startsWith('csrftoken='));
        return cookie ? decodeURIComponent(cookie.split('=')[1]) : '';
    }

    function agregarBurbuja(texto, tipo) {
        const p = document.createElement('p');
        p.className = tipo === 'user' ? 'user-msg' : 'bot-msg';
        p.textContent = texto;
        chatBody.appendChild(p);
        return p;
    }

    async function enviarMensajeChatbot() {
        const mensaje = chatInput.value.trim();
        if (!mensaje) return;

        agregarBurbuja(mensaje, 'user');
        chatInput.value = '';
        chatInput.disabled = true;
        sendBtn.disabled = true;

        const burbujaCargando = agregarBurbuja('✍️ Anotando tu pedido...', 'bot');
        burbujaCargando.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

        try {
            const res = await fetch('/api/chatbot/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': obtenerCSRF()
                },
                body: JSON.stringify({
                    mensaje: mensaje,
                    historial: historialChat
                })
            });

            const data = await res.json();
            burbujaCargando.textContent = data.respuesta || '¡Hola! ¿En qué te ayudo hoy?';

            historialChat.push({ rol: 'user', texto: mensaje });
            historialChat.push({ rol: 'model', texto: burbujaCargando.textContent });

            if (Array.isArray(data.acciones_carrito) && data.acciones_carrito.length > 0) {
                data.acciones_carrito.forEach(item => {
                    const idLimpio = String(item.id).startsWith('promo-')
                        ? item.id
                        : parseInt(item.id, 10);
                    const cantidad = Math.max(1, parseInt(item.cantidad, 10) || 1);

                    for (let i = 0; i < cantidad; i++) {
                        if (typeof agregarAlCarrito === 'function') {
                            agregarAlCarrito(idLimpio, item.nombre, item.precio);
                        }
                    }
                });
            }
        } catch (error) {
            console.error('Error en Garzón Virtual:', error);
            burbujaCargando.textContent = '⚠️ Tuve un problema de conexión. Intenta de nuevo en un momento.';
        } finally {
            chatInput.disabled = false;
            sendBtn.disabled = false;
            chatInput.focus();
            burbujaCargando.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
    }

    sendBtn.addEventListener('click', enviarMensajeChatbot);
    chatInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') enviarMensajeChatbot();
    });
});