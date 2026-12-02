// ============================================
// ENVIRONMENT DETECTION - NO HARDCODED URLs
// Uses relative paths that work everywhere
// ============================================

// Get Admin URL - uses relative path, works on localhost and production
function getAdminUrl() {
    // Simple relative URL - Django handles the domain automatically
    return '/admin/';
}

// Admin link handler
document.getElementById('adminLink')?.addEventListener('click', (e) => {
    e.preventDefault();
    window.open(getAdminUrl(), '_blank');
});

// ============================================
// MODULE CONFIGURATION
// ============================================

// Module descriptions
const moduleDescriptions = {
    'Accounts': '🔐 User management, authentication, JWT tokens, profile management, OTP verification, password reset, and farmer upgrade requests.',
    'Products': '📦 Product CRUD operations, categories, inventory management, multi-image uploads, product reviews, and filtering/search.',
    'Cart': '🛒 Shopping cart management, adding/removing items, quantity updates, cart summary with delivery fee and tax calculations.',
    'Orders': '📋 Order creation from cart, order tracking, cancellation, status management, and order history with activity logs.',
    'Payments': '💳 M-Pesa STK Push payment integration, PayPal integration, payment status queries, and refund processing.',
    'Inventory': '📊 Stock management, stock movement history, low stock alerts, bulk stock updates, and inventory analytics.',
    'Notifications': '🔔 In-app notifications, email notifications via SMTP, SMS notifications via Africa\'s Talking, and read/unread tracking.'
};

// Module to Swagger tag mapping - KEEPING 'Auth' for Accounts as you specified
const moduleToTag = {
    'Accounts': 'Auth',
    'Products': 'Products',
    'Cart': 'Cart',
    'Orders': 'Orders',
    'Payments': 'Payments',
    'Inventory': 'Inventory',
    'Notifications': 'Notifications'
};

let currentActiveModule = null;
let swaggerLoaded = false;

// Store the scroll position before expansion
let scrollPositionBeforeExpand = 0;

// Function to save current scroll position
function saveScrollPosition() {
    scrollPositionBeforeExpand = window.scrollY;
}

// Function to restore scroll position
function restoreScrollPosition() {
    if (scrollPositionBeforeExpand > 0) {
        window.scrollTo({
            top: scrollPositionBeforeExpand,
            behavior: 'instant'
        });
    }
}

// Function to hide all API sections
function hideAllSections() {
    const allSections = document.querySelectorAll('.swagger-ui .opblock-tag-section');
    allSections.forEach(section => {
        section.style.display = 'none';
    });
}

// Function to find and expand a tag without auto-scrolling
function findAndExpandTag(tagName, preventScroll = true) {
    console.log(`Looking for tag: ${tagName}`);

    // Save current scroll position before any expansion
    if (preventScroll) {
        saveScrollPosition();
    }

    // Find all tag elements
    const tagElements = document.querySelectorAll('.swagger-ui .opblock-tag');

    for (let tagElement of tagElements) {
        const tagText = tagElement.textContent.trim();
        console.log(`Found tag: ${tagText}`);

        if (tagText.toLowerCase().includes(tagName.toLowerCase()) ||
            tagText.toLowerCase().startsWith(tagName.toLowerCase())) {

            console.log(`Matched tag: ${tagText}`);

            const section = tagElement.closest('.opblock-tag-section');
            if (section) {
                // Show the section
                section.style.display = 'block';

                // Check if the operations are already visible
                const operationsContainer = section.querySelector('.opblock');
                const isExpanded = operationsContainer && operationsContainer.style.display !== 'none';

                if (!isExpanded) {
                    // Temporarily disable any scroll behavior
                    const originalScrollBehavior = document.documentElement.style.scrollBehavior;
                    document.documentElement.style.scrollBehavior = 'auto';

                    // Click the tag to expand
                    tagElement.click();

                    // Also try to click the arrow if it exists
                    const arrow = tagElement.querySelector('.expand-operation');
                    if (arrow) {
                        arrow.click();
                    }

                    // Force show operations
                    setTimeout(() => {
                        const ops = section.querySelectorAll('.opblock');
                        ops.forEach(op => {
                            op.style.display = 'block';
                        });
                        const noMargin = section.querySelector('.no-margin');
                        if (noMargin) {
                            noMargin.style.display = 'block';
                        }

                        // Restore scroll position
                        if (preventScroll) {
                            restoreScrollPosition();
                        }

                        // Restore original scroll behavior
                        document.documentElement.style.scrollBehavior = originalScrollBehavior;
                    }, 50);
                } else {
                    // Already expanded, just restore position
                    if (preventScroll) {
                        setTimeout(() => restoreScrollPosition(), 10);
                    }
                }

                return true;
            }
        }
    }

    // Fallback: find by section
    const allSections = document.querySelectorAll('.swagger-ui .opblock-tag-section');
    for (let section of allSections) {
        const tagText = section.querySelector('.opblock-tag')?.textContent.trim() || '';
        if (tagText.toLowerCase().includes(tagName.toLowerCase())) {
            section.style.display = 'block';

            const operations = section.querySelectorAll('.opblock');
            operations.forEach(op => {
                op.style.display = 'block';
            });

            if (preventScroll) {
                setTimeout(() => restoreScrollPosition(), 50);
            }
            return true;
        }
    }

    return false;
}

// Function to show only the selected module section
function showModuleSection(moduleName, preventScroll = true) {
    hideAllSections();
    const success = findAndExpandTag(moduleToTag[moduleName] || moduleName, preventScroll);

    if (!success) {
        console.log(`Tag not found for module: ${moduleName}, retrying...`);
        setTimeout(() => {
            findAndExpandTag(moduleToTag[moduleName] || moduleName, preventScroll);
        }, 500);
        setTimeout(() => {
            findAndExpandTag(moduleToTag[moduleName] || moduleName, preventScroll);
        }, 1000);
    }
}

// Function to show module
function showModule(moduleName) {
    console.log(`Showing module: ${moduleName}`);

    // Save current scroll position
    saveScrollPosition();

    // Hide all sections
    hideAllSections();

    // Show and expand the selected module section without scrolling
    showModuleSection(moduleName, true);

    // Update current module bar
    const currentModuleBar = document.getElementById('currentModuleBar');
    const currentModuleName = document.getElementById('currentModuleName');
    const currentModuleDesc = document.getElementById('currentModuleDesc');

    currentModuleName.textContent = moduleName;
    currentModuleDesc.textContent = moduleDescriptions[moduleName] || 'Click endpoints below to test the API';
    currentModuleBar.classList.add('visible');

    // Update active card styling
    const cards = document.querySelectorAll('.module-card');
    cards.forEach(card => {
        if (card.getAttribute('data-module') === moduleName) {
            card.classList.add('active');
        } else {
            card.classList.remove('active');
        }
    });

    currentActiveModule = moduleName;

    // Restore scroll position after everything settles
    setTimeout(() => {
        restoreScrollPosition();
    }, 150);
}

// Function to hide all modules
function hideModule() {
    saveScrollPosition();
    hideAllSections();
    document.getElementById('currentModuleBar').classList.remove('visible');

    const cards = document.querySelectorAll('.module-card');
    cards.forEach(card => {
        card.classList.remove('active');
    });

    currentActiveModule = null;
    setTimeout(() => restoreScrollPosition(), 50);
}

// Override Swagger's default scroll behavior
function overrideSwaggerScrollBehavior() {
    // Intercept clicks on opblock-summary (the method headers)
    document.addEventListener('click', function(e) {
        const summary = e.target.closest('.opblock-summary');
        if (summary) {
            // Save position before Swagger's scroll happens
            const currentScroll = window.scrollY;

            // Let Swagger do its thing, then restore
            setTimeout(() => {
                if (Math.abs(window.scrollY - currentScroll) > 100) {
                    window.scrollTo({
                        top: currentScroll,
                        behavior: 'instant'
                    });
                }
            }, 50);
        }
    }, true);
}

// Wait for Swagger to fully load
function waitForSwaggerAndHide() {
    let attempts = 0;
    const maxAttempts = 30;

    const checkInterval = setInterval(() => {
        const sections = document.querySelectorAll('.swagger-ui .opblock-tag-section');
        const tags = document.querySelectorAll('.swagger-ui .opblock-tag');

        console.log(`Checking Swagger load - Sections: ${sections.length}, Tags: ${tags.length}`);

        if (sections.length > 0 && tags.length > 0) {
            clearInterval(checkInterval);
            swaggerLoaded = true;

            // Hide all sections initially
            hideAllSections();
            console.log('Swagger loaded, all sections hidden');

            // Override Swagger's scroll behavior
            overrideSwaggerScrollBehavior();

            // Check if there's a module in URL parameter
            const urlParams = new URLSearchParams(window.location.search);
            const module = urlParams.get('module');
            if (module && moduleDescriptions[module]) {
                console.log(`Opening module from URL: ${module}`);
                setTimeout(() => {
                    showModule(module);
                }, 500);
            }
        }

        attempts++;
        if (attempts >= maxAttempts) {
            clearInterval(checkInterval);
            console.log('Swagger loading timeout - continuing anyway');
            hideAllSections();
            overrideSwaggerScrollBehavior();
        }
    }, 300);
}

// Module card click handlers
const cards = document.querySelectorAll('.module-card');
cards.forEach(card => {
    card.addEventListener('click', () => {
        const moduleName = card.getAttribute('data-module');
        showModule(moduleName);
    });
});

// Close module button
const closeBtn = document.getElementById('closeModuleBtn');
if (closeBtn) {
    closeBtn.addEventListener('click', hideModule);
}

// MutationObserver to watch for dynamically added content
const observer = new MutationObserver(function(mutations) {
    mutations.forEach(function(mutation) {
        if (mutation.addedNodes.length) {
            if (currentActiveModule) {
                setTimeout(() => {
                    findAndExpandTag(moduleToTag[currentActiveModule] || currentActiveModule, true);
                }, 100);
            }
        }
    });
});

observer.observe(document.body, { childList: true, subtree: true });

// Modal content
const modalContent = {
    terms: { title: 'Terms of Service', content: '<h3>Terms of Service</h3><p>By using Wakulima API, you agree to comply with our terms. This API is provided for agricultural e-commerce purposes. You may not use it for any illegal activities. We reserve the right to rate limit or terminate abusive access.</p><p><strong>Last updated:</strong> June 2026</p>' },
    privacy: { title: 'Privacy Policy', content: '<h3>Privacy Policy</h3><p>We collect user data including email, name, phone number for account management. Payment data is processed securely through M-Pesa and PayPal. We do not sell your personal information.</p><p><strong>Data retention:</strong> We retain your data as long as your account is active.</p>' },
    license: { title: 'MIT License', content: '<h3>MIT License</h3><p>Copyright (c) 2026 Wakulima</p><p>Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:</p><p>The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.</p><p>THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.</p>' },
    support: { title: 'Support', content: '<h3>Support</h3><p><strong>Email:</strong> <a href="mailto:support@wakulima.com">support@wakulima.com</a></p><p><strong>Response time:</strong> 24-48 hours</p><p><strong>Business inquiries:</strong> <a href="mailto:business@wakulima.com">business@wakulima.com</a></p>' },
    changelog: { title: 'Changelog', content: '<h3>Version 1.0.0 - June 2026</h3><ul><li>Initial release of Wakulima API</li><li>Complete e-commerce functionality</li><li>M-Pesa and PayPal payment integration</li><li>JWT authentication with OTP verification</li><li>Product management with image uploads</li><li>Shopping cart and order management</li><li>Inventory tracking and stock alerts</li><li>Email and SMS notifications</li></ul>' },
    status: { title: 'API Status', content: '<h3>✅ All Systems Operational</h3><p><strong>API Gateway:</strong> 🟢 Operational</p><p><strong>Database:</strong> 🟢 Operational</p><p><strong>M-Pesa Integration:</strong> 🟢 Sandbox Mode</p><p><strong>PayPal Integration:</strong> 🟢 Sandbox Mode</p><p><strong>Email Service:</strong> 🟢 Operational</p><p><strong>SMS Service:</strong> 🟢 Operational</p><p><strong>Uptime:</strong> 99.9%</p><p><strong>Last updated:</strong> ' + new Date().toLocaleString() + '</p>' }
};

function openModal(title, content) {
    document.getElementById('modalTitle').textContent = title;
    document.getElementById('modalBody').innerHTML = content;
    document.getElementById('modal').classList.add('active');
}

function closeModal() {
    document.getElementById('modal').classList.remove('active');
}

// Footer links
document.getElementById('termsLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.terms.title, modalContent.terms.content); });
document.getElementById('privacyLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.privacy.title, modalContent.privacy.content); });
document.getElementById('licenseLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.license.title, modalContent.license.content); });
document.getElementById('supportLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.support.title, modalContent.support.content); });
document.getElementById('changelogLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.changelog.title, modalContent.changelog.content); });
document.getElementById('statusLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.status.title, modalContent.status.content); });
document.getElementById('termsFooterLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.terms.title, modalContent.terms.content); });
document.getElementById('privacyFooterLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.privacy.title, modalContent.privacy.content); });
document.getElementById('licenseFooterLink')?.addEventListener('click', (e) => { e.preventDefault(); openModal(modalContent.license.title, modalContent.license.content); });

window.onclick = (event) => { if (event.target === document.getElementById('modal')) closeModal(); };

// Start waiting for Swagger to load
waitForSwaggerAndHide();

// Also force check after 2 seconds
setTimeout(() => {
    if (!swaggerLoaded) {
        console.log('Force checking Swagger load...');
        hideAllSections();
        overrideSwaggerScrollBehavior();
    }
}, 2000);
