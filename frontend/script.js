
const API_URL = window.TWIGGY_API_URL || "http://127.0.0.1:8000/api";

// HTML ELEMENTS
const loginSection = document.getElementById("login-section");
const chatSection = document.getElementById("chat-section");
const loginForm = document.getElementById("login-form");
const signupForm = document.getElementById("signup-form");
const authTitle = document.getElementById("auth-title");
const authSubtitle = document.getElementById("auth-subtitle");
const authTogglePrompt = document.getElementById("auth-toggle-prompt");
const authToggleButton = document.getElementById("auth-toggle-button");
const loginMessage = document.getElementById("login-message");
const logoutButton = document.getElementById("logout-btn");
const welcomeMessage = document.getElementById("welcome-message");
const profileForm = document.getElementById("profile-form");
const profileMessage = document.getElementById("profile-message");
const restaurantSearchForm = document.getElementById("restaurant-search-form");
const restaurantResults = document.getElementById("restaurant-results");
const restaurantSearchMessage = document.getElementById("restaurant-search-message");

const chatBox = document.getElementById("chat-box");
const userInput = document.getElementById("user-input");
const sendButton = document.getElementById("send-btn");

const viewCartButton = document.getElementById("view-cart-btn");
const cartBox = document.getElementById("cart-box");
const cartMessage = document.getElementById("cart-message");
const cartBudgetMessage = document.getElementById("cart-budget-message");

const previewButton = document.getElementById("preview-order-btn");
const orderPreview = document.getElementById("order-preview");
const orderHistoryButton = document.getElementById("order-history-btn");
const orderHistory = document.getElementById("order-history");
const orderHistoryMessage = document.getElementById("order-history-message");
const trackOrderButton = document.getElementById("track-order-btn");
const trackOrderIdInput = document.getElementById("track-order-id");
const trackedOrder = document.getElementById("tracked-order");

const ORDER_STATUS_ACTIONS = {
    PLACED: {
        nextStatus: "ACCEPTED",
        label: "Restaurant accepts order"
    },
    ACCEPTED: {
        nextStatus: "PREPARING",
        label: "Restaurant starts preparing"
    },
    PREPARING: {
        nextStatus: "OUT_FOR_DELIVERY",
        label: "Restaurant sends order for delivery"
    },
    OUT_FOR_DELIVERY: {
        nextStatus: "DELIVERED",
        label: "Simulate delivery completion"
    }
};

// LOGIN TOKEN
let accessToken = sessionStorage.getItem("twiggy_token");
let agentConversationId = sessionStorage.getItem("twiggy_conversation_id");
let currentProfile = null;
let cartTotal = 0;

// Cache dish information
const dishCache = {};

function clearUserWorkspace() {
    currentProfile = null;
    cartTotal = 0;
    chatBox.replaceChildren();
    addMessage("Hello! 👋 Welcome to Twiggy Genie. What would you like to eat today?", "bot");
    cartBox.replaceChildren();
    orderPreview.replaceChildren();
    orderHistory.replaceChildren();
    restaurantResults.replaceChildren();
    trackedOrder.replaceChildren();
    cartMessage.textContent = "";
    profileMessage.textContent = "";
    restaurantSearchMessage.textContent = "";
    orderHistoryMessage.textContent = "";
    profileForm.reset();
    restaurantSearchForm.reset();
    trackOrderIdInput.value = "";
    userInput.value = "";
    document.getElementById("profile-panel").open = false;
    welcomeMessage.textContent = "";
    updateBudgetFeedback();
}

function handleExpiredSession() {
    sessionStorage.removeItem("twiggy_token");
    sessionStorage.removeItem("twiggy_conversation_id");
    accessToken = null;
    agentConversationId = null;
    clearUserWorkspace();
    showLogin("Your session has expired. Please log in again.");
}

async function apiFetch(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (accessToken) {
        headers.set("Authorization", `Bearer ${accessToken}`);
    }
    if (options.body && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
    }

    const response = await fetch(`${API_URL}${path}`, {
        ...options,
        headers
    });

    if (response.status === 401 && accessToken) {
        handleExpiredSession();
    }

    return response;
}

async function responseData(response) {
    try {
        return await response.json();
    } catch {
        return {};
    }
}

function apiError(data, fallback) {
    const detail = data && data.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail.message === "string") return detail.message;
    if (Array.isArray(detail)) {
        return detail.map(item => item.msg || "Invalid input").join("; ");
    }
    return fallback;
}

async function requestJSON(path, options = {}, fallback = "Request failed") {
    const response = await apiFetch(path, options);
    const data = await responseData(response);
    if (!response.ok) {
        throw new Error(apiError(data, fallback));
    }
    return data;
}

// SHOW CHAT
function showChat(name = "") {
    loginSection.hidden = true;
    chatSection.hidden = false;
    welcomeMessage.textContent = name ? `Signed in as ${name}` : "";
}

// SHOW LOGIN
function showLogin(message = "") {
    loginSection.hidden = false;
    chatSection.hidden = true;
    if (message) loginMessage.textContent = message;
}

function setAuthMode(isSignup) {
    loginForm.hidden = isSignup;
    signupForm.hidden = !isSignup;
    authTitle.textContent = isSignup ? "Create Account" : "Welcome Back!";
    authSubtitle.textContent = isSignup
        ? "Sign up to start your food journey"
        : "Sign in to continue your food journey";
    authTogglePrompt.textContent = isSignup ? "Already have an account?" : "Don't have an account?";
    authToggleButton.textContent = isSignup ? "Log in" : "Sign up";
    authToggleButton.setAttribute(
        "aria-label",
        isSignup ? "I already have an account" : "Create an account"
    );
    authToggleButton.setAttribute("aria-controls", isSignup ? "login-form" : "signup-form");
    loginMessage.textContent = "";
}

async function initializeWorkspace() {
    showChat();
    try {
        await loadProfile();
        profileMessage.textContent = "";
    } catch (error) {
        if (!accessToken) throw error;
        profileMessage.textContent = `⚠️ ${error.message}`;
    }
    if (!accessToken) return;
    await Promise.all([viewCart(), loadOrderHistory()]);
}

async function restoreSession() {
    if (!accessToken) return;
    loginMessage.textContent = "Checking your session...";
    try {
        await initializeWorkspace();
    } catch (error) {
        console.error("Session restore error:", error);
        loginMessage.textContent = error.message;
    }
}

// LOGIN
loginForm.addEventListener("submit", async function(event) {
    event.preventDefault();

    const identifier = document.getElementById("login-identifier").value.trim();
    const password = document.getElementById("login-password").value;
    const isEmail = identifier.includes("@");

    loginMessage.textContent = "Logging in...";

    try {
        const response = await fetch(`${API_URL}/auth/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                email: isEmail ? identifier : null,
                phone: isEmail ? null : identifier,
                password
            })
        });

        const data = await responseData(response);

        if (!response.ok) {
            throw new Error(apiError(data, "Login failed"));
        }

        accessToken = data.access_token;
        sessionStorage.setItem("twiggy_token", accessToken);
        agentConversationId = null;
        sessionStorage.removeItem("twiggy_conversation_id");

        loginForm.reset();
        loginMessage.textContent = "";
        await initializeWorkspace();

        addMessage(
            "✅ Login successful! Welcome to Twiggy Genie.",
            "bot"
        );

    } catch (error) {
        console.error("Login error:", error);
        loginMessage.textContent = error.message;
    }
});

signupForm.addEventListener("submit", async function(event) {
    event.preventDefault();
    const email = document.getElementById("signup-email").value.trim();
    const phone = document.getElementById("signup-phone").value.trim();
    const name = document.getElementById("signup-name").value.trim();
    const password = document.getElementById("signup-password").value;

    if (!email && !phone) {
        loginMessage.textContent = "Enter an email address or phone number to create an account.";
        return;
    }

    loginMessage.textContent = "Creating your account...";
    try {
        const response = await fetch(`${API_URL}/auth/signup`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, email: email || null, phone: phone || null, password })
        });
        const data = await responseData(response);
        if (!response.ok) {
            throw new Error(apiError(data, "Unable to create account."));
        }

        signupForm.reset();
        setAuthMode(false);
        document.getElementById("login-identifier").value = email || phone;
        loginMessage.textContent = data.message || "Account created. Please log in.";
    } catch (error) {
        console.error("Signup error:", error);
        loginMessage.textContent = error.message;
    }
});

authToggleButton.addEventListener("click", () => {
    setAuthMode(signupForm.hidden);
});

// PROFILE AND PREFERENCES
async function loadProfile() {
    const profile = await requestJSON(
        "/auth/profile",
        { method: "GET" },
        "Unable to load your profile."
    );
    currentProfile = profile;
    document.getElementById("profile-city").value = profile.city || "";
    document.getElementById("profile-address").value = profile.address || "";
    document.getElementById("profile-diet").value = profile.diet || "veg";
    document.getElementById("profile-allergens").value =
        Array.isArray(profile.allergens) ? profile.allergens.join(", ") : "";
    document.getElementById("profile-budget").value = profile.budget || 500;
    if (!document.getElementById("search-city").value && profile.city) {
        document.getElementById("search-city").value = profile.city;
    }
    return profile;
}

profileForm.addEventListener("submit", async event => {
    event.preventDefault();
    profileMessage.textContent = "Saving your preferences...";

    const allergens = document.getElementById("profile-allergens").value
        .split(",")
        .map(item => item.trim())
        .filter(Boolean);
    const profile = {
        city: document.getElementById("profile-city").value.trim(),
        address: document.getElementById("profile-address").value.trim(),
        diet: document.getElementById("profile-diet").value,
        allergens,
        budget: Number(document.getElementById("profile-budget").value)
    };

    try {
        const result = await requestJSON(
            "/auth/profile",
            { method: "PUT", body: JSON.stringify(profile) },
            "Unable to save your preferences."
        );
        currentProfile = { ...currentProfile, ...result };
        document.getElementById("search-city").value = result.city;
        profileMessage.textContent = "Preferences saved.";
        await viewCart();
    } catch (error) {
        console.error("Profile update error:", error);
        profileMessage.textContent = `⚠️ ${error.message}`;
    }
});

// RESTAURANT SEARCH AND FILTERS
restaurantSearchForm.addEventListener("submit", async event => {
    event.preventDefault();
    const params = new URLSearchParams();
    const city = document.getElementById("search-city").value.trim()
        || (document.getElementById("search-max-eta").value && currentProfile?.city)
        || "";
    const cuisine = document.getElementById("search-cuisine").value.trim();
    const minRating = document.getElementById("search-rating").value;
    const maxPrice = document.getElementById("search-price-band").value;
    const maxEta = document.getElementById("search-max-eta").value.trim();

    if (city) params.set("city", city);
    if (cuisine) params.set("cuisine", cuisine);
    if (minRating) params.set("min_rating", minRating);
    if (maxPrice) params.set("max_price_band", maxPrice);
    if (maxEta) params.set("max_eta_minutes", maxEta);
    if (document.getElementById("search-open-only").checked) {
        params.set("open_only", "true");
    }
    if (document.getElementById("search-veg-only").checked) {
        params.set("veg_only", "true");
    }

    restaurantResults.replaceChildren();
    restaurantSearchMessage.textContent = "Searching restaurants...";
    const searchButton = document.getElementById("search-button");
    searchButton.disabled = true;

    try {
        const data = await requestJSON(
            `/restaurants?${params.toString()}`,
            { method: "GET" },
            "Unable to search restaurants."
        );
        const restaurants = Array.isArray(data.restaurants) ? data.restaurants : [];
        if (restaurants.length === 0) {
            restaurantSearchMessage.textContent =
                "No restaurants match those filters. Try a different city or widen your filters.";
            return;
        }

        restaurantSearchMessage.textContent =
            `${restaurants.length} restaurant${restaurants.length === 1 ? "" : "s"} found.`;
        restaurants.forEach(restaurant => {
            const card = document.createElement("article");
            card.className = "restaurant-card";
            const title = document.createElement("h3");
            title.textContent = restaurant.name || "Restaurant";
            card.appendChild(title);

            const details = [
                restaurant.city && `City: ${restaurant.city}`,
                restaurant.cuisine && `Cuisine: ${restaurant.cuisine}`,
                restaurant.rating != null && `Rating: ${restaurant.rating}`,
                restaurant.price_band != null && `Price band: ${restaurant.price_band}`,
                restaurant.is_open != null && `Availability: ${restaurant.is_open ? "Open" : "Closed"}`,
                restaurant.estimated_eta_minutes != null &&
                    `Estimated ETA: ${restaurant.estimated_eta_minutes} minutes`
            ].filter(Boolean);
            details.forEach(text => {
                const line = document.createElement("p");
                line.textContent = text;
                card.appendChild(line);
            });

            const menuButton = document.createElement("button");
            menuButton.type = "button";
            menuButton.textContent = "View menu";
            menuButton.addEventListener("click", () => {
                getMenu(restaurant.id, restaurant.name);
            });
            card.appendChild(menuButton);
            restaurantResults.appendChild(card);
        });
    } catch (error) {
        console.error("Restaurant search error:", error);
        restaurantSearchMessage.textContent = `⚠️ ${error.message}`;
    } finally {
        searchButton.disabled = false;
    }
});

// DISPLAY CHAT MESSAGES
function addMessage(message, sender) {
    const messageDiv = document.createElement("div");

    messageDiv.classList.add("message", sender);
    messageDiv.textContent = message;

    chatBox.appendChild(messageDiv);
    chatBox.scrollTop = chatBox.scrollHeight;

    return messageDiv;
}

// CHAT WITH THE AUTHENTICATED GENIE AGENT
async function sendMessage() {
    const message = userInput.value.trim();

    if (message === "") return;

    addMessage(message, "user");
    userInput.value = "";
    sendButton.disabled = true;
    chatBox.querySelectorAll(".agent-confirmation").forEach(
        confirmation => confirmation.remove()
    );

    const loadingMessage = addMessage(
        "🤖 Genie is thinking...",
        "bot"
    );

    try {
        const data = await requestJSON("/agent/chat", {
            method: "POST",
            body: JSON.stringify({
                message,
                conversation_id: agentConversationId
            })
        }, "Genie could not process that request.");

        if (data.conversation_id) {
            agentConversationId = data.conversation_id;
            sessionStorage.setItem(
                "twiggy_conversation_id",
                agentConversationId
            );
        }

        loadingMessage.remove();
        renderAgentResponse(data);
        await viewCart();

    } catch (error) {
        console.error("Genie agent error:", error);
        loadingMessage.textContent = `⚠️ ${error.message}`;

    } finally {
        sendButton.disabled = false;
    }
}

function renderAgentResponse(data) {
    if (data.message) {
        addMessage(data.message, "bot");
    }

    const confirmation = data.confirmation;
    if (!confirmation) return;

    const card = document.createElement("div");
    card.className = "agent-confirmation";

    if (
        confirmation.kind === "place_order" &&
        confirmation.preview
    ) {
        const preview = confirmation.preview;
        const heading = document.createElement("h3");
        heading.textContent = "📦 Order preview";
        card.appendChild(heading);

        (preview.items || []).forEach(item => {
            const line = document.createElement("p");
            line.textContent =
                `${item.name} × ${item.quantity} — ₹${item.subtotal}`;
            card.appendChild(line);
        });

        const total = document.createElement("p");
        total.textContent = `Total: ₹${preview.total}`;
        card.appendChild(total);

        if (preview.requires_extra_confirmation) {
            const warning = document.createElement("p");
            warning.textContent =
                "This order exceeds ₹2,000 and needs additional confirmation.";
            card.appendChild(warning);
        }

        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "✅ Confirm & Place Order";
        button.addEventListener("click", () => {
            const isHighValue = Boolean(
                preview.requires_extra_confirmation
            );
            const prompt = isHighValue
                ? `This order is ₹${preview.total}, above ₹2,000. Place it?`
                : `Place this order for ₹${preview.total}?`;
            if (window.confirm(prompt)) {
                submitAgentAction(
                    "confirm_order",
                    button,
                    isHighValue
                );
            }
        });
        card.appendChild(button);
    } else if (confirmation.kind === "cancel_order") {
        const prompt = document.createElement("p");
        prompt.textContent =
            `Confirm cancellation of order ${confirmation.order_id}?`;
        card.appendChild(prompt);

        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "Confirm Cancellation";
        button.addEventListener("click", () => {
            if (
                window.confirm(
                    `Are you sure you want to cancel order ${confirmation.order_id}?`
                )
            ) {
                submitAgentAction("confirm_cancel", button);
            }
        });
        card.appendChild(button);
    }

    chatBox.appendChild(card);
    chatBox.scrollTop = chatBox.scrollHeight;
}

async function submitAgentAction(action, button, confirmHighValue = false) {
    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = "Processing...";

    try {
        const data = await requestJSON("/agent/chat", {
            method: "POST",
            body: JSON.stringify({
                action,
                message: action === "confirm_order"
                    ? "Confirm order placement"
                    : "Confirm order cancellation",
                conversation_id: agentConversationId,
                confirm_high_value: confirmHighValue
            })
        }, "Unable to complete the action.");

        renderAgentResponse(data);
        await viewCart();
        if (data.order_result || data.cancel_result) {
            await loadOrderHistory();
        }
        if (data.cancel_result && trackOrderIdInput.value.trim()) {
            await trackOrder();
        }
    } catch (error) {
        console.error("Genie confirmation error:", error);
        addMessage(`⚠️ ${error.message}`, "bot");
        button.disabled = false;
        button.textContent = originalText;
    }
}

// GET RESTAURANT MENU
async function getMenu(restaurantId, restaurantName) {
    addMessage(`Show menu for ${restaurantName}`, "user");

    const loadingMessage = addMessage(
        "📖 Loading menu...",
        "bot"
    );

    try {
        const [restaurant, data] = await Promise.all([
            requestJSON(
                `/restaurants/${encodeURIComponent(restaurantId)}`,
                { method: "GET" },
                "Unable to load restaurant details."
            ),
            requestJSON(
                `/restaurants/${encodeURIComponent(restaurantId)}/menu`,
                { method: "GET" },
                "Unable to load menu."
            )
        ]);

        const dishes = Array.isArray(data)
            ? data
            : data.dishes || [];

        if (dishes.length === 0) {
            loadingMessage.textContent = "No dishes found.";
            return;
        }

        // Save dish details for cart display
        dishes.forEach(dish => {
            dishCache[dish.id] = dish;
        });

        loadingMessage.textContent =
            `🍽️ Menu for ${restaurant.name || restaurantName}` +
            (restaurant.description ? ` — ${restaurant.description}` : "");

        const menuContainer = document.createElement("div");
        menuContainer.className = "menu-results";

        dishes.slice(0, 10).forEach(dish => {
            const card = document.createElement("div");
            card.className = "dish-card";

            const name = document.createElement("h4");
            name.textContent = dish.name;

            const price = document.createElement("p");
            price.textContent = `💰 ₹${dish.price}`;

            const diet = document.createElement("p");
            diet.textContent = `🥗 ${dish.veg_type}`;

            const addButton = document.createElement("button");
            addButton.type = "button";
            addButton.textContent = "Add to Cart";

            addButton.addEventListener("click", () => {
                addToCart(dish.id, dish.name);
            });

            card.append(name, price, diet, addButton);
            menuContainer.appendChild(card);
        });

        chatBox.appendChild(menuContainer);
        chatBox.scrollTop = chatBox.scrollHeight;

    } catch (error) {
        console.error("Menu error:", error);
        loadingMessage.textContent = `⚠️ ${error.message}`;
    }
}

// ADD DISH TO CART
async function addToCart(dishId, dishName) {
    cartMessage.textContent = "";
    const loadingMessage = addMessage(
        `Adding ${dishName} to cart...`,
        "bot"
    );

    try {
        await requestJSON("/cart/add", {
            method: "POST",
            body: JSON.stringify({
                dish_id: dishId,
                quantity: 1
            })
        }, "Unable to add item.");

        loadingMessage.textContent =
            `✅ ${dishName} added to your cart!`;
        await viewCart();

    } catch (error) {
        console.error("Cart error:", error);
        loadingMessage.textContent = `⚠️ ${error.message}`;
    }
}

// FIND DISH DETAILS USING EXISTING MENU ENDPOINTS
async function findDishDetails(dishIds) {
    const missingIds = dishIds.filter(id => !dishCache[id]);

    if (missingIds.length === 0) {
        return;
    }

    const data = await requestJSON(
        "/restaurants",
        { method: "GET" },
        "Unable to load restaurants."
    );
    const restaurants = data.restaurants || [];

    for (const restaurant of restaurants) {
        const response = await apiFetch(
            `/restaurants/${encodeURIComponent(restaurant.id)}/menu`,
            { method: "GET" }
        );
        if (response.status === 401) {
            throw new Error("Your session has expired. Please log in again.");
        }
        if (!response.ok) continue;
        const menuData = await responseData(response);

        const dishes = Array.isArray(menuData)
            ? menuData
            : menuData.dishes || [];

        dishes.forEach(dish => {
            dishCache[dish.id] = dish;
        });

        const allFound = missingIds.every(id => dishCache[id]);

        if (allFound) {
            break;
        }
    }
}

// VIEW CART
async function viewCart() {
    cartBox.textContent = "🛒 Loading your cart...";

    try {
        const data = await requestJSON(
            "/cart",
            { method: "GET" },
            "Unable to load cart."
        );

        const cart = data.cart || {};
        const dishIds = Object.keys(cart);

        cartBox.replaceChildren();

        const heading = document.createElement("h3");
        heading.textContent = "🛒 Your Shopping Cart";
        cartBox.appendChild(heading);

        if (dishIds.length === 0) {
            cartTotal = 0;
            const emptyMessage = document.createElement("p");
            emptyMessage.textContent = "Your cart is empty!";
            cartBox.appendChild(emptyMessage);
            updateBudgetFeedback();
            return;
        }

        await findDishDetails(dishIds);

        let total = 0;

        for (const dishId of dishIds) {
            const dish = dishCache[dishId];

            if (!dish) {
                throw new Error(
                    `Dish details not found for ${dishId}`
                );
            }

            const quantity = Number(cart[dishId]);
            const price = Number(dish.price || 0);
            const subtotal = price * quantity;

            total += subtotal;

            const itemDiv = document.createElement("div");
            itemDiv.className = "cart-item";

            const itemDetails = document.createElement("div");
            const itemName = document.createElement("h3");
            itemName.textContent = dish.name;
            const itemPrice = document.createElement("p");
            itemPrice.textContent =
                `₹${price.toFixed(2)} each · ${quantity} × ₹${price.toFixed(2)} = ₹${subtotal.toFixed(2)}`;
            itemDetails.append(itemName, itemPrice);

            const controls = document.createElement("div");
            controls.className = "cart-item-controls";
            const quantityLabel = document.createElement("label");
            quantityLabel.className = "visually-hidden";
            quantityLabel.htmlFor = `quantity-${dishId}`;
            quantityLabel.textContent = `Quantity for ${dish.name}`;

            const quantityInput = document.createElement("input");
            quantityInput.id = `quantity-${dishId}`;
            quantityInput.className = "quantity-field";
            quantityInput.type = "number";
            quantityInput.min = "1";
            quantityInput.step = "1";
            quantityInput.value = String(quantity);

            const updateButton = document.createElement("button");
            updateButton.type = "button";
            updateButton.className = "button-secondary";
            updateButton.textContent = "Update";
            updateButton.addEventListener("click", () => {
                updateCartQuantity(dishId, quantityInput.value, updateButton);
            });

            const removeButton = document.createElement("button");
            removeButton.type = "button";
            removeButton.className = "button-secondary";
            removeButton.textContent = "Remove";
            removeButton.addEventListener("click", () => {
                removeCartItem(dishId, removeButton);
            });

            controls.append(
                quantityLabel,
                quantityInput,
                updateButton,
                removeButton
            );
            itemDiv.append(itemDetails, controls);
            cartBox.appendChild(itemDiv);
        }

        cartTotal = total;
        const totalElement = document.createElement("h3");
        totalElement.textContent =
            `Total: ₹${total.toFixed(2)}`;

        cartBox.appendChild(totalElement);
        updateBudgetFeedback();

    } catch (error) {
        console.error("View cart error:", error);
        cartBox.textContent = `⚠️ ${error.message}`;
        cartTotal = 0;
        updateBudgetFeedback();
    }
}

function updateBudgetFeedback() {
    const budget = Number(currentProfile?.budget);
    const hasBudget = Number.isFinite(budget) && budget > 0;
    const overBudget = hasBudget && cartTotal > budget;
    if (hasBudget) {
        cartBudgetMessage.textContent = overBudget
            ? `⚠️ Cart total ₹${cartTotal.toFixed(2)} exceeds your ₹${budget.toFixed(2)} budget. Reduce the cart before checkout.`
            : `Budget: ₹${budget.toFixed(2)} · Cart total: ₹${cartTotal.toFixed(2)}.`;
    } else {
        cartBudgetMessage.textContent = "Save a default budget in your profile to enable budget-aware checkout.";
    }
    cartBudgetMessage.classList.toggle("budget-warning", overBudget);
    previewButton.disabled = cartTotal <= 0 || overBudget;
}

async function updateCartQuantity(dishId, quantityValue, button) {
    const quantity = Number(quantityValue);
    if (!Number.isInteger(quantity) || quantity < 1) {
        cartMessage.textContent = "Enter a whole-number quantity of at least 1.";
        return;
    }

    button.disabled = true;
    cartMessage.textContent = "Updating cart...";
    try {
        await requestJSON(
            `/cart/${encodeURIComponent(dishId)}`,
            { method: "PUT", body: JSON.stringify({ quantity }) },
            "Unable to update the item quantity."
        );
        cartMessage.textContent = "Cart quantity updated.";
        await viewCart();
    } catch (error) {
        console.error("Cart quantity update error:", error);
        cartMessage.textContent = `⚠️ ${error.message}`;
        button.disabled = false;
    }
}

async function removeCartItem(dishId, button) {
    button.disabled = true;
    cartMessage.textContent = "Removing item...";
    try {
        await requestJSON(
            `/cart/${encodeURIComponent(dishId)}`,
            { method: "DELETE" },
            "Unable to remove the item."
        );
        cartMessage.textContent = "Item removed from your cart.";
        await viewCart();
    } catch (error) {
        console.error("Cart removal error:", error);
        cartMessage.textContent = `⚠️ ${error.message}`;
        button.disabled = false;
    }
}

// LOAD ORDER HISTORY
async function loadOrderHistory() {
    orderHistory.textContent = "Loading order history...";

    try {
        const data = await requestJSON(
            "/orders",
            { method: "GET" },
            "Unable to load order history."
        );

        orderHistory.replaceChildren();

        if (!Array.isArray(data) || data.length === 0) {
            orderHistory.textContent = "No orders yet.";
            return;
        }

        [...data]
            .sort((first, second) =>
                new Date(second.created_at).getTime() -
                new Date(first.created_at).getTime()
            )
            .forEach(order => {
                const entry = document.createElement("article");
                entry.className = "order-entry";
                const details = [
                    `Order ID: ${order.order_id}`,
                    `Total: ₹${order.total}`,
                    `Status: ${order.status}`,
                    `Date: ${new Date(order.created_at).toLocaleString()}`
                ];

                details.forEach(text => {
                    const line = document.createElement("p");
                    line.textContent = text;
                    entry.appendChild(line);
                });

                renderOrderStatusAction(order, entry);

                if (!["OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"].includes(order.status)) {
                    const cancelButton = document.createElement("button");
                    cancelButton.type = "button";
                    cancelButton.className = "button-secondary";
                    cancelButton.textContent = "Cancel Order";
                    cancelButton.addEventListener("click", () => {
                        cancelOrder(order.order_id, cancelButton);
                    });
                    entry.appendChild(cancelButton);
                }

                orderHistory.appendChild(entry);
            });
    } catch (error) {
        console.error("Order history error:", error);
        orderHistory.textContent = `⚠️ ${error.message}`;
    }
}

function renderOrderStatusAction(order, container) {
    const action = ORDER_STATUS_ACTIONS[order.status];
    if (!action) return;

    const button = document.createElement("button");
    button.type = "button";
    button.className = "button-secondary";
    button.textContent = `${action.label}: ${action.nextStatus}`;
    button.addEventListener("click", () => {
        advanceOrderStatus(order.order_id, action.nextStatus, button);
    });
    container.appendChild(button);
}

async function advanceOrderStatus(orderId, expectedStatus, button) {
    button.disabled = true;
    orderHistoryMessage.textContent = "";

    try {
        const data = await requestJSON(
            `/orders/${encodeURIComponent(orderId)}/advance`,
            { method: "POST" },
            "Unable to update the order status."
        );
        const updatedOrder = data && data.order;

        if (
            !updatedOrder ||
            updatedOrder.order_id !== orderId ||
            updatedOrder.status !== expectedStatus
        ) {
            throw new Error("The updated order status could not be verified.");
        }

        trackOrderIdInput.value = orderId;
        renderTrackedOrder(updatedOrder);
        orderHistoryMessage.textContent =
            `Simulated order status updated to ${updatedOrder.status}.`;
        await loadOrderHistory();
    } catch (error) {
        console.error("Order status update error:", error);
        const message = `⚠️ ${error.message}`;
        orderHistoryMessage.textContent = message;

        if (trackOrderIdInput.value.trim() === orderId) {
            const errorMessage = document.createElement("p");
            errorMessage.className = "feedback";
            errorMessage.textContent = message;
            trackedOrder.appendChild(errorMessage);
        }

        if (button.isConnected) {
            button.disabled = false;
        }
    }
}

// CANCEL ORDER
async function cancelOrder(orderId, button) {
    if (!window.confirm(`Are you sure you want to cancel order ${orderId}?`)) {
        return;
    }

    orderHistoryMessage.textContent = "";
    button.disabled = true;

    try {
        const data = await requestJSON(
            `/orders/${encodeURIComponent(orderId)}/cancel`,
            { method: "POST" },
            "Unable to cancel this order. Please try again."
        );

        orderHistoryMessage.textContent =
            data.message || "Order cancelled successfully.";
        await loadOrderHistory();
        if (trackOrderIdInput.value.trim() === orderId) {
            await trackOrder();
        }
    } catch (error) {
        console.error("Cancel order error:", error);
        orderHistoryMessage.textContent = `⚠️ ${error.message}`;
        button.disabled = false;
    }
}

function renderTrackedOrder(order) {
    trackedOrder.replaceChildren();

    const details = [
        `Order ID: ${order.order_id}`,
        `Total: ₹${order.total}`,
        `Status: ${order.status}`,
        `Date: ${new Date(order.created_at).toLocaleString()}`
    ];

    details.forEach(text => {
        const line = document.createElement("p");
        line.textContent = text;
        trackedOrder.appendChild(line);
    });

    renderOrderStatusAction(order, trackedOrder);
}

// TRACK ORDER
async function trackOrder() {
    const orderId = trackOrderIdInput.value.trim();

    if (!orderId) {
        trackedOrder.textContent = "Please enter an order ID.";
        return;
    }

    trackedOrder.textContent = "Loading order...";

    try {
        const response = await apiFetch(
            `/orders/${encodeURIComponent(orderId)}`,
            { method: "GET" }
        );
        const data = await responseData(response);

        if (response.status === 404) {
            throw new Error("Order not found. Check the order ID and try again.");
        }

        if (!response.ok) {
            throw new Error(apiError(data, "Unable to track order."));
        }

        renderTrackedOrder(data);
    } catch (error) {
        console.error("Track order error:", error);
        trackedOrder.textContent = `⚠️ ${error.message}`;
    }
}

// ORDER PREVIEW
async function previewOrder() {
    const budget = Number(currentProfile?.budget);
    if (Number.isFinite(budget) && budget > 0 && cartTotal > budget) {
        orderPreview.textContent =
            `Your cart total exceeds your ₹${budget.toFixed(2)} budget. Update the cart before checkout.`;
        return;
    }
    if (cartTotal <= 0) {
        orderPreview.textContent = "Add items to your cart before checkout.";
        return;
    }

    orderPreview.textContent =
        "📦 Preparing your order preview...";

    try {
        const data = await requestJSON(
            "/orders/preview",
            { method: "POST" },
            "Unable to preview order."
        );

        if (!Array.isArray(data.items)) {
            throw new Error("Invalid order preview response");
        }

        orderPreview.replaceChildren();

        const heading = document.createElement("h3");
        heading.textContent = "📦 Your Order Summary";
        orderPreview.appendChild(heading);

        data.items.forEach(item => {
            const p = document.createElement("p");

            p.textContent =
                `${item.name} × ${item.quantity} — ₹${item.subtotal}`;

            orderPreview.appendChild(p);
        });

        const total = document.createElement("h3");
        total.textContent = `Total: ₹${data.total}`;
        orderPreview.appendChild(total);

        if (data.requires_extra_confirmation) {
            const warning = document.createElement("p");

            warning.textContent =
                "⚠️ Your order exceeds ₹2,000. Extra confirmation is required.";

            orderPreview.appendChild(warning);
        }

        const message = document.createElement("p");
        message.textContent =
            "Please confirm before placing your order.";

        orderPreview.appendChild(message);

        const placeButton = document.createElement("button");
        placeButton.type = "button";
        placeButton.textContent = "✅ Confirm & Place Order";

        placeButton.addEventListener("click", () => {
            placeOrder(
                data.confirmation_id,
                data.requires_extra_confirmation,
                placeButton
            );
        });

        orderPreview.appendChild(placeButton);

    } catch (error) {
        console.error("Preview error:", error);
        orderPreview.textContent = `⚠️ ${error.message}`;
    }
}

// PLACE ORDER
async function placeOrder(
    confirmationId,
    requiresExtraConfirmation,
    button
) {
    let confirmHighValue = false;

    if (requiresExtraConfirmation) {
        confirmHighValue = window.confirm(
            "Your order is above ₹2,000. Do you want to confirm this high-value order?"
        );

        if (!confirmHighValue) return;

    } else {
        const confirmed = window.confirm(
            "Are you sure you want to place this order?"
        );

        if (!confirmed) return;
    }

    button.disabled = true;
    button.textContent = "Placing order...";

    try {
        const data = await requestJSON("/orders/place", {
            method: "POST",
            body: JSON.stringify({
                confirmation_id: confirmationId,
                confirm_high_value: confirmHighValue
            })
        }, "Unable to place order.");

        orderPreview.replaceChildren();

        const success = document.createElement("h3");
        success.textContent = "🎉 Order Placed Successfully!";

        const orderId = document.createElement("p");
        orderId.textContent = `Order ID: ${data.order_id}`;

        const status = document.createElement("p");
        status.textContent = `Status: ${data.status}`;

        const total = document.createElement("p");
        total.textContent = `Total: ₹${data.total}`;

        orderPreview.append(
            success,
            orderId,
            status,
            total
        );

        trackOrderIdInput.value = data.order_id;
        await trackOrder();
        await viewCart();
        await loadOrderHistory();

    } catch (error) {
        console.error("Place order error:", error);

        button.disabled = false;
        button.textContent = "✅ Confirm & Place Order";

        const errorMessage = document.createElement("p");
        errorMessage.textContent = `⚠️ ${error.message}`;

        orderPreview.appendChild(errorMessage);
    }
}

// LOGOUT
async function logout() {
    let revocationFailed = false;

    if (accessToken) {
        try {
            const response = await apiFetch("/auth/logout", { method: "POST" });

            if (!response.ok) {
                const data = await responseData(response);
                throw new Error(apiError(data, "Unable to revoke session."));
            }
        } catch (error) {
            console.error("Logout error:", error);
            revocationFailed = true;
        }
    }

    sessionStorage.removeItem("twiggy_token");
    sessionStorage.removeItem("twiggy_conversation_id");
    accessToken = null;
    agentConversationId = null;
    clearUserWorkspace();
    showLogin();
    loginMessage.textContent = revocationFailed
        ? "You are logged out here, but server-side revocation could not be confirmed."
        : "You have logged out.";
}

// BUTTON EVENTS
sendButton.addEventListener("click", sendMessage);

userInput.addEventListener("keydown", function(event) {
    if (event.key === "Enter") {
        event.preventDefault();
        sendMessage();
    }
});

if (viewCartButton) {
    viewCartButton.addEventListener("click", viewCart);
}

if (previewButton && orderPreview) {
    previewButton.addEventListener("click", previewOrder);
}

if (orderHistoryButton && orderHistory) {
    orderHistoryButton.addEventListener("click", loadOrderHistory);
}

if (trackOrderButton && trackOrderIdInput && trackedOrder) {
    trackOrderButton.addEventListener("click", trackOrder);
}

if (logoutButton) {
    logoutButton.addEventListener("click", logout);
}

restoreSession();

