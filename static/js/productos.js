// Lógica del Carrito de Compras adaptada a Django
let carrito = JSON.parse(localStorage.getItem('carritoSanguchon')) || [];

function actualizarBotonCarrito() {
    const btnCarrito = document.querySelector('.cart-btn');
    if (!btnCarrito) return;

    const cantidadTotal = carrito.reduce((total, item) => total + item.cantidad, 0);
    const precioTotal = carrito.reduce((total, item) => total + (item.precio * item.cantidad), 0);

    if (cantidadTotal > 0) {
        btnCarrito.innerText = `🛒 Carrito (${cantidadTotal}) - $${precioTotal.toLocaleString('es-CL')}`;
    } else {
        btnCarrito.innerText = `🛒 Carrito (0)`;
    }
}

function agregarAlCarrito(idProducto, nombre, precio) {
    const itemEnCarrito = carrito.find(item => item.id === idProducto);

    if (itemEnCarrito) {
        itemEnCarrito.cantidad++;
    } else {
        carrito.push({
            id: idProducto,
            nombre: nombre,
            precio: parseInt(precio),
            cantidad: 1
        });
    }

    localStorage.setItem('carritoSanguchon', JSON.stringify(carrito));
    actualizarBotonCarrito();
}

function abrirCarrito() {
    document.getElementById('cart-sidebar').classList.add('active');
    document.getElementById('cart-overlay').classList.add('active');
    dibujarCarritoLateral();
}

function cerrarCarrito() {
    document.getElementById('cart-sidebar').classList.remove('active');
    document.getElementById('cart-overlay').classList.remove('active');
}

function dibujarCarritoLateral() {
    const contenedorItems = document.getElementById('cart-items');
    const precioTotalSpan = document.getElementById('cart-total-price');
    if (!contenedorItems) return;

    contenedorItems.innerHTML = '';

    if (carrito.length === 0) {
        contenedorItems.innerHTML = '<p style="text-align:center; color:#666;">Tu carrito está vacío 🍔</p>';
        if (precioTotalSpan) precioTotalSpan.innerText = '$0';
        return;
    }

    let totalPlata = 0;

    carrito.forEach((item, index) => {
        const subtotal = item.precio * item.cantidad;
        totalPlata += subtotal;

        contenedorItems.innerHTML += `
            <div class="cart-item">
                <div class="cart-item-info">
                    <h4>${item.nombre}</h4>
                    <p>${item.cantidad} x $${item.precio.toLocaleString('es-CL')} = $${subtotal.toLocaleString('es-CL')}</p>
                </div>
                <button class="remove-item-btn" onclick="quitarDelCarrito(${index})">🗑️</button>
            </div>
        `;
    });

    if (precioTotalSpan) {
        precioTotalSpan.innerText = `$${totalPlata.toLocaleString('es-CL')}`;
    }
}

function quitarDelCarrito(indice) {
    carrito.splice(indice, 1);
    localStorage.setItem('carritoSanguchon', JSON.stringify(carrito));
    actualizarBotonCarrito();
    dibujarCarritoLateral();
}

//------------------------------
// Pasarela de Pago
//------------------------------
function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

async function pagarPedido() {
    if (carrito.length === 0) {
        alert("¡Tu carrito está vacío! Agrega algo rico primero.");
        return;
    }

    const inputCorreo = document.getElementById('cart-correo');
    const correo = inputCorreo ? inputCorreo.value.trim() : '';

    if (!correo || !correo.includes('@') || !correo.includes('.')) {
        alert("Por favor ingresa un correo electrónico válido para enviarte tu número de orden.");
        if (inputCorreo) inputCorreo.focus();
        return;
    }

    const inputComentarios = document.getElementById('cart-comentarios');
    const comentarios = inputComentarios ? inputComentarios.value.trim() : '';
    const btnPagar = document.getElementById('btn-pagar');

    if (btnPagar) {
        btnPagar.disabled = true;
        btnPagar.innerText = "Procesando...";
    }

    try {
        const response = await fetch('/procesar_pago/', { 
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCookie('csrftoken')
            },
            body: JSON.stringify({ 
                carrito: carrito,
                comentarios: comentarios,
                correo_cliente: correo
            })
        });

        const data = await response.json();

        if (!response.ok) {
            alert(data.error || "No se pudo procesar el pedido en este momento.");
            if (response.status === 403) {
                window.location.reload();
            }
            return;
        }

        if (data.link_de_pago) {
            // Guarda el correo en localStorage para comodidad en futuras compras
            localStorage.setItem('correoClienteSanguchon', correo);
            window.location.href = data.link_de_pago;
        } else {
            alert("Error al generar el link de pago.");
        }
    } catch (error) {
        console.error("Error de conexión:", error);
        alert("No se pudo conectar con el servidor para procesar el pago.");
    } finally {
        if (btnPagar) {
            btnPagar.disabled = false;
            btnPagar.innerText = "Pagar Pedido";
        }
    }
}

document.addEventListener('DOMContentLoaded', () => {
    actualizarBotonCarrito();

    // Autocompleta el correo si el cliente ya compró antes
    const correoGuardado = localStorage.getItem('correoClienteSanguchon');
    const inputCorreo = document.getElementById('cart-correo');
    if (correoGuardado && inputCorreo) {
        inputCorreo.value = correoGuardado;
    }

    const btnCarrito = document.querySelector('.cart-btn');
    if (btnCarrito) {
        btnCarrito.addEventListener('click', abrirCarrito);
    }

    const btnCerrar = document.getElementById('close-cart-btn');
    const overlay = document.getElementById('cart-overlay');
    
    if (btnCerrar) btnCerrar.addEventListener('click', cerrarCarrito);
    if (overlay) overlay.addEventListener('click', cerrarCarrito);
});