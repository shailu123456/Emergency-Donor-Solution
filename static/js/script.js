// BloodLink — Futuristic 3D Healthcare Dashboard
// Three.js 3D Beating Heart (+ SVG Fallback), Assistant, Live Search, Radar Map & Validation

document.addEventListener("DOMContentLoaded", () => {
    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // 1. Mobile Navigation Toggle
    const navToggle = document.getElementById("navToggle");
    const navMenu = document.getElementById("navMenu");
    if (navToggle && navMenu) {
        navToggle.addEventListener("click", () => {
            const isOpen = navToggle.getAttribute("aria-expanded") === "true";
            navToggle.setAttribute("aria-expanded", String(!isOpen));
            navMenu.classList.toggle("open", !isOpen);
        });
    }

    // 2. Dynamic Footer Year
    const yearEl = document.getElementById("currentYear");
    if (yearEl) {
        yearEl.textContent = new Date().getFullYear();
    }

    // 3. Floating Glowing Lavender & Crimson Particles
    const particleContainer = document.getElementById("bloodParticles");
    if (particleContainer && !prefersReducedMotion) {
        for (let i = 0; i < 16; i += 1) {
            const drop = document.createElement("span");
            drop.className = i % 3 === 0 ? "particle-drop particle-red" : "particle-drop";
            drop.style.left = `${(i * 6.8 + 3) % 96}%`;
            drop.style.animationDuration = `${11 + (i % 5) * 2.5}s`;
            drop.style.animationDelay = `${-(i * 1.3)}s`;
            particleContainer.appendChild(drop);
        }
    }

    // 4. Animated Counting Numbers
    document.querySelectorAll("[data-count-to]").forEach((el) => {
        const target = Number(el.getAttribute("data-count-to") || "0");
        if (prefersReducedMotion || target <= 0) {
            el.textContent = String(target);
            return;
        }
        const duration = 850;
        const start = performance.now();
        const step = (now) => {
            const progress = Math.min((now - start) / duration, 1);
            const eased = 1 - (1 - progress) ** 3;
            el.textContent = String(Math.round(target * eased));
            if (progress < 1) requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
    });

    // 5. Three.js Realistic GLB Anatomical Beating Heart + Synchronized Red Glow + 3D Particles
    const heartCanvas = document.getElementById("heart3dCanvas");
    const heartStage = document.getElementById("heartCenterStage");

    const initThreeHeart = () => {
        if (!heartCanvas || typeof window.THREE === "undefined") return;
        const THREE = window.THREE;
        const modelUrl = heartCanvas.getAttribute("data-model-url") || "/static/models/anatomical_heart.glb";

        const width = heartCanvas.clientWidth || 420;
        const height = heartCanvas.clientHeight || 380;

        const renderer = new THREE.WebGLRenderer({
            canvas: heartCanvas,
            alpha: true,
            antialias: true,
            powerPreference: "high-performance",
        });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.setSize(width, height, false);
        renderer.outputEncoding = THREE.sRGBEncoding;

        const scene = new THREE.Scene();
        const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 100);
        camera.position.set(0, 0.2, 5.2);

        // Futuristic medical studio lighting
        scene.add(new THREE.AmbientLight(0xffd6db, 0.65));

        const keyLight = new THREE.DirectionalLight(0xffffff, 1.6);
        keyLight.position.set(3.2, 4.5, 4.0);
        scene.add(keyLight);

        const rimCyan = new THREE.PointLight(0xa5f3fc, 1.25, 14);
        rimCyan.position.set(-3.4, 2.2, -1.8);
        scene.add(rimCyan);

        const beatLight = new THREE.PointLight(0xff2e43, 1.8, 12);
        beatLight.position.set(0.2, -0.4, 2.6);
        scene.add(beatLight);

        const heartRoot = new THREE.Group();
        scene.add(heartRoot);

        // Floating 3D blood/energy particles around the heart
        const particleCount = 64;
        const particlePos = new Float32Array(particleCount * 3);
        for (let i = 0; i < particleCount; i += 1) {
            const angle = Math.random() * Math.PI * 2;
            const radius = 1.45 + Math.random() * 1.15;
            particlePos[i * 3] = Math.cos(angle) * radius;
            particlePos[i * 3 + 1] = (Math.random() - 0.5) * 2.6;
            particlePos[i * 3 + 2] = Math.sin(angle) * radius;
        }
        const particleGeo = new THREE.BufferGeometry();
        particleGeo.setAttribute("position", new THREE.BufferAttribute(particlePos, 3));
        const particleMat = new THREE.PointsMaterial({
            color: 0xff6b78,
            size: 0.045,
            transparent: true,
            opacity: 0.75,
        });
        const particles3d = new THREE.Points(particleGeo, particleMat);
        scene.add(particles3d);

        // Load real GLB anatomical heart model
        if (typeof THREE.GLTFLoader !== "undefined") {
            const loader = new THREE.GLTFLoader();
            loader.load(
                modelUrl,
                (gltf) => {
                    const model = gltf.scene;
                    model.scale.set(1.05, 1.05, 1.05);
                    model.position.set(0, -0.15, 0);
                    heartRoot.add(model);
                },
                undefined,
                (_err) => {
                    // Silent fallback if GLB cannot be loaded
                }
            );
        }

        let targetRotX = 0.06;
        let targetRotY = -0.22;

        if (heartStage) {
            heartStage.addEventListener("mousemove", (e) => {
                const rect = heartStage.getBoundingClientRect();
                const nx = ((e.clientX - rect.left) / rect.width - 0.5) * 2;
                const ny = ((e.clientY - rect.top) / rect.height - 0.5) * 2;
                targetRotY = nx * 0.55;
                targetRotX = ny * 0.28;
            });
            heartStage.addEventListener("mouseleave", () => {
                targetRotX = 0.06;
                targetRotY = -0.22;
            });
        }

        const clock = new THREE.Clock();
        const animate = () => {
            requestAnimationFrame(animate);
            const t = clock.getElapsedTime();

            if (!prefersReducedMotion) {
                // Natural double-peak lub-dub contraction & expansion
                const cycle = (t * 1.15) % 1;
                const lub = Math.exp(-Math.pow((cycle - 0.14) / 0.055, 2)) * 0.085;
                const dub = Math.exp(-Math.pow((cycle - 0.32) / 0.05, 2)) * 0.058;
                const pulse = lub + dub;
                const beatScale = 1 + pulse;

                heartRoot.scale.set(beatScale, beatScale, beatScale);
                heartRoot.position.y = Math.sin(t * 1.5) * 0.07;

                // Synchronized soft red glow with each heartbeat
                beatLight.intensity = 1.4 + pulse * 26;
                if (heartStage) {
                    heartStage.style.setProperty("--beat-glow", (0.28 + pulse * 4.5).toFixed(3));
                }

                // Subtle continuous rotation + floating 3D particles
                particles3d.rotation.y = t * 0.14;
                heartRoot.rotation.y += (targetRotY + Math.sin(t * 0.45) * 0.18 - heartRoot.rotation.y) * 0.05;
            } else {
                heartRoot.rotation.y += (targetRotY - heartRoot.rotation.y) * 0.05;
            }

            heartRoot.rotation.x += (targetRotX - heartRoot.rotation.x) * 0.05;
            renderer.render(scene, camera);
        };
        animate();

        window.addEventListener("resize", () => {
            const w = heartCanvas.clientWidth || 420;
            const h = heartCanvas.clientHeight || 380;
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h, false);
        });
    };

    if (heartCanvas) {
        initThreeHeart();
    }

    // 6. Interactive BloodLink Assistant Panel
    const assistantForm = document.getElementById("assistantForm");
    const assistantInput = document.getElementById("assistantInput");
    const assistantReply = document.getElementById("assistantReply");
    const assistantChips = document.querySelectorAll("[data-assistant-prompt]");

    const answerAssistant = (queryText) => {
        if (!assistantReply) return;
        const q = queryText.toLowerCase();
        if (q.includes("o-") || q.includes("universal")) {
            assistantReply.textContent = "O− is the universal red cell donor for emergencies. Hospitals must always verify cross-match compatibility before transfusion.";
        } else if (q.includes("find") || q.includes("donor")) {
            assistantReply.textContent = "Select any blood group card below or open 'Find Donors' to filter nearby available donors on the radar map.";
        } else if (q.includes("emergency") || q.includes("request")) {
            assistantReply.textContent = "Click 'Emergency Request' in the navbar or below the 3D heart to submit an urgent blood request to SQLite.";
        } else {
            assistantReply.textContent = "I can help you check blood group availability, locate nearby donors, or start an emergency blood request.";
        }
    };

    assistantChips.forEach((chip) => {
        chip.addEventListener("click", () => {
            const prompt = chip.getAttribute("data-assistant-prompt") || "";
            answerAssistant(prompt);
        });
    });

    if (assistantForm && assistantInput) {
        assistantForm.addEventListener("submit", (e) => {
            e.preventDefault();
            const val = assistantInput.value.trim();
            if (val) {
                answerAssistant(val);
                assistantInput.value = "";
            }
        });
    }

    // 7. Interactive Blood Group Cards + Live AJAX Donor Search + Interactive Map
    const bloodCards = document.querySelectorAll(".blood-group-card[data-blood-group]");
    const searchForm = document.getElementById("liveDonorSearchForm");
    const searchBloodSelect = document.getElementById("liveBloodGroup");
    const searchLocationInput = document.getElementById("liveLocation");
    const searchRadiusSelect = document.getElementById("liveRadius");
    const searchBtn = document.getElementById("liveSearchBtn");
    const resultsContainer = document.getElementById("liveDonorResults");
    const resultsCountEl = document.getElementById("liveResultsCount");
    const mapPinsGroup = document.getElementById("mapDonorPins");
    const mapTooltip = document.getElementById("mapTooltip");

    const renderMapPins = (donors) => {
        if (!mapPinsGroup) return;
        mapPinsGroup.innerHTML = "";
        if (!donors || donors.length === 0) {
            if (mapTooltip) {
                mapTooltip.textContent = "No matching donor markers in the selected search filter.";
            }
            return;
        }

        const cx = 200;
        const cy = 135;
        donors.slice(0, 12).forEach((donor, idx) => {
            const angle = (idx / Math.max(donors.slice(0, 12).length, 1)) * Math.PI * 2 + 0.4;
            const ring = donor.distance_km != null
                ? Math.min(28 + donor.distance_km * 4, 105)
                : 46 + (idx % 3) * 26;
            const x = Math.round(cx + Math.cos(angle) * ring);
            const y = Math.round(cy + Math.sin(angle) * (ring * 0.72));

            const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
            g.setAttribute("class", "map-pin-node");
            g.setAttribute("tabindex", "0");

            const pulse = document.createElementNS("http://www.w3.org/2000/svg", "circle");
            pulse.setAttribute("cx", String(x));
            pulse.setAttribute("cy", String(y));
            pulse.setAttribute("r", "11");
            pulse.setAttribute("fill", "rgba(139, 92, 246, 0.25)");

            const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
            dot.setAttribute("cx", String(x));
            dot.setAttribute("cy", String(y));
            dot.setAttribute("r", "5.5");
            dot.setAttribute("fill", donor.availability === "Available" ? "#10B981" : "#EF4444");
            dot.setAttribute("stroke", "#ffffff");
            dot.setAttribute("stroke-width", "1.5");

            const label = `${donor.donor_code} • ${donor.blood_group} • ${donor.area}, ${donor.city} (${donor.availability})${
                donor.distance_km != null ? ` • ${donor.distance_km} km` : ""
            }`;

            const showInfo = () => {
                if (mapTooltip) mapTooltip.textContent = label;
            };
            g.addEventListener("mouseenter", showInfo);
            g.addEventListener("click", showInfo);
            g.addEventListener("focus", showInfo);

            g.appendChild(pulse);
            g.appendChild(dot);
            mapPinsGroup.appendChild(g);
        });

        if (mapTooltip) {
            mapTooltip.textContent = `Showing ${donors.length} anonymized donor marker${donors.length === 1 ? "" : "s"}. Hover or click a pin to inspect area & status.`;
        }
    };

    const renderDonorResults = (donors) => {
        if (!resultsContainer) return;
        if (resultsCountEl) {
            resultsCountEl.textContent = `${donors.length} match${donors.length === 1 ? "" : "es"}`;
        }
        renderMapPins(donors);

        if (!donors || donors.length === 0) {
            resultsContainer.innerHTML = `
                <div class="empty-state" style="grid-column: 1 / -1;">
                    <p class="empty-state-title">No Matching Donors Found</p>
                    <p class="empty-state-text">Try selecting another blood group or broadening the city/area filter.</p>
                </div>
            `;
            return;
        }

        resultsContainer.innerHTML = donors
            .map((d) => {
                const isAvail = d.availability === "Available";
                const pillClass = isAvail ? "status-available" : "status-unavailable";
                const distHtml = d.distance_km != null
                    ? `<span class="form-hint">${d.distance_km} km away</span>`
                    : `<span class="form-hint">City &amp; Area Match</span>`;
                return `
                    <article class="donor-result-card">
                        <div class="donor-result-head">
                            <div style="display:flex;align-items:center;gap:10px;">
                                <span class="blood-chip">${d.blood_group}</span>
                                <div>
                                    <strong>${d.donor_code}</strong>
                                    <p class="form-hint">${d.area}, ${d.city}</p>
                                </div>
                            </div>
                            <span class="status-pill ${pillClass}">
                                <span class="status-dot" aria-hidden="true"></span>
                                ${d.availability}
                            </span>
                        </div>
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            ${distHtml}
                            <span class="form-hint">Contact Protected</span>
                        </div>
                    </article>
                `;
            })
            .join("");
    };

    const runLiveDonorSearch = async () => {
        if (!searchForm) return;
        const params = new URLSearchParams();
        if (searchBloodSelect && searchBloodSelect.value) {
            params.set("blood_group", searchBloodSelect.value);
        }
        if (searchLocationInput && searchLocationInput.value.trim()) {
            params.set("location", searchLocationInput.value.trim());
        }
        if (searchRadiusSelect && searchRadiusSelect.value) {
            params.set("radius", searchRadiusSelect.value);
        }

        if (searchBtn) searchBtn.classList.add("is-loading");
        try {
            const resp = await fetch(`/api/donors/search?${params.toString()}`);
            if (resp.ok) {
                const data = await resp.json();
                renderDonorResults(data.donors || []);
            }
        } catch (_err) {
            // Preserve server-rendered fallback if offline
        } finally {
            if (searchBtn) searchBtn.classList.remove("is-loading");
        }
    };

    if (searchForm) {
        searchForm.addEventListener("submit", (event) => {
            event.preventDefault();
            runLiveDonorSearch();
        });
    }

    bloodCards.forEach((card) => {
        card.addEventListener("click", () => {
            const bg = card.getAttribute("data-blood-group") || "";
            const alreadySelected = card.classList.contains("selected");
            bloodCards.forEach((c) => c.classList.remove("selected"));

            if (!alreadySelected) {
                card.classList.add("selected");
                if (searchBloodSelect) searchBloodSelect.value = bg;
            } else if (searchBloodSelect) {
                searchBloodSelect.value = "";
            }
            runLiveDonorSearch();
            const searchSection = document.getElementById("donor-search");
            if (searchSection) {
                searchSection.scrollIntoView({ behavior: prefersReducedMotion ? "auto" : "smooth", block: "start" });
            }
        });
    });

    const initialDonorsScript = document.getElementById("initialDonorsData");
    if (initialDonorsScript) {
        try {
            renderMapPins(JSON.parse(initialDonorsScript.textContent || "[]"));
        } catch (_err) {
            // Ignore
        }
    }

    // 8. Password Visibility Toggles
    document.querySelectorAll("[data-toggle-password]").forEach((toggleBtn) => {
        toggleBtn.addEventListener("click", () => {
            const targetId = toggleBtn.getAttribute("data-toggle-password");
            const input = targetId ? document.getElementById(targetId) : null;
            if (!input) return;
            const isHidden = input.type === "password";
            input.type = isHidden ? "text" : "password";
            toggleBtn.textContent = isHidden ? "Hide" : "Show";
            toggleBtn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
        });
    });

    // 9. Client-Side Form Validation (Donor, Hospital & Emergency Request)
    const emailRegex = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
    const phoneAllowedRegex = /^[0-9+\-\s()]+$/;
    const validBloodGroups = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
    const validAvailability = ["Available", "Not Available"];
    const validUrgency = ["Normal", "Urgent", "Critical"];

    const setFieldError = (fieldId, message) => {
        const input = document.getElementById(fieldId);
        const errorEl = document.getElementById(`error-${fieldId}`);
        if (errorEl) errorEl.textContent = message;
        if (input) {
            input.classList.toggle("is-invalid", Boolean(message));
            if (fieldId === "contact_consent") {
                const consentBox = input.closest(".consent-box");
                if (consentBox) consentBox.classList.toggle("is-invalid", Boolean(message));
            }
        }
    };

    const registerForm = document.getElementById("donorRegisterForm");
    if (registerForm) {
        registerForm.addEventListener("submit", (event) => {
            let isValid = true;
            let firstInvalid = null;
            const mark = (id, msg) => {
                setFieldError(id, msg);
                if (msg) {
                    isValid = false;
                    if (!firstInvalid) firstInvalid = document.getElementById(id);
                }
            };

            const fullName = document.getElementById("full_name").value.trim();
            mark("full_name", fullName.length < 2 ? "Please enter your full name (at least 2 characters)." : "");

            const email = document.getElementById("email").value.trim();
            mark("email", !email || !emailRegex.test(email) ? "Please enter a valid email address." : "");

            const phone = document.getElementById("phone").value.trim();
            const digits = phone.replace(/\D/g, "");
            mark("phone", !phone || !phoneAllowedRegex.test(phone) || digits.length < 7 || digits.length > 15 ? "Please enter a valid phone number (7 to 15 digits)." : "");

            mark("blood_group", validBloodGroups.includes(document.getElementById("blood_group").value) ? "" : "Please select a valid blood group.");
            mark("city", document.getElementById("city").value.trim().length < 2 ? "Please enter your city." : "");
            mark("area", document.getElementById("area").value.trim().length < 2 ? "Please enter your area." : "");
            mark("availability", validAvailability.includes(document.getElementById("availability").value) ? "" : "Please select availability.");

            const pw = document.getElementById("password").value;
            if (pw.length < 8 || !/[A-Za-z]/.test(pw) || !/[0-9]/.test(pw)) {
                mark("password", "Password must be 8+ characters with at least one letter and one number.");
            } else {
                mark("password", "");
            }

            const cpw = document.getElementById("confirm_password").value;
            mark("confirm_password", !cpw || pw !== cpw ? "Passwords do not match." : "");

            mark("contact_consent", document.getElementById("contact_consent").checked ? "" : "You must consent to receive emergency donation requests.");

            if (!isValid) {
                event.preventDefault();
                if (firstInvalid) firstInvalid.focus();
            }
        });
    }

    const hospitalRegisterForm = document.getElementById("hospitalRegisterForm");
    if (hospitalRegisterForm) {
        hospitalRegisterForm.addEventListener("submit", (event) => {
            let isValid = true;
            let firstInvalid = null;
            const mark = (id, msg) => {
                setFieldError(id, msg);
                if (msg) {
                    isValid = false;
                    if (!firstInvalid) firstInvalid = document.getElementById(id);
                }
            };

            mark("hospital_name", document.getElementById("hospital_name").value.trim().length < 3 ? "Please enter the hospital name (at least 3 characters)." : "");
            const email = document.getElementById("email").value.trim();
            mark("email", !email || !emailRegex.test(email) ? "Please enter a valid email address." : "");
            const phone = document.getElementById("phone").value.trim();
            const digits = phone.replace(/\D/g, "");
            mark("phone", !phone || !phoneAllowedRegex.test(phone) || digits.length < 7 || digits.length > 15 ? "Please enter a valid phone number (7 to 15 digits)." : "");
            mark("city", document.getElementById("city").value.trim().length < 2 ? "Please enter your city." : "");
            mark("area", document.getElementById("area").value.trim().length < 2 ? "Please enter your area." : "");

            const pw = document.getElementById("password").value;
            if (pw.length < 8 || !/[A-Za-z]/.test(pw) || !/[0-9]/.test(pw)) {
                mark("password", "Password must be 8+ characters with at least one letter and one number.");
            } else {
                mark("password", "");
            }

            const cpw = document.getElementById("confirm_password").value;
            mark("confirm_password", !cpw || pw !== cpw ? "Passwords do not match." : "");

            if (!isValid) {
                event.preventDefault();
                if (firstInvalid) firstInvalid.focus();
            }
        });
    }

    ["donorLoginForm", "hospitalLoginForm"].forEach((formId) => {
        const form = document.getElementById(formId);
        if (!form) return;
        form.addEventListener("submit", (event) => {
            let isValid = true;
            const email = document.getElementById("email").value.trim();
            const pw = document.getElementById("password").value;
            if (!email || !emailRegex.test(email)) {
                setFieldError("email", "Please enter a valid email address.");
                isValid = false;
            } else {
                setFieldError("email", "");
            }
            if (!pw) {
                setFieldError("password", "Please enter your password.");
                isValid = false;
            } else {
                setFieldError("password", "");
            }
            if (!isValid) event.preventDefault();
        });
    });

    const bloodRequestForm = document.getElementById("bloodRequestForm");
    if (bloodRequestForm) {
        bloodRequestForm.addEventListener("submit", (event) => {
            let isValid = true;
            const mark = (id, msg) => {
                setFieldError(id, msg);
                if (msg) isValid = false;
            };
            mark("blood_group", validBloodGroups.includes(document.getElementById("blood_group").value) ? "" : "Please select a valid blood group.");
            const units = Number(document.getElementById("units_needed").value.trim());
            mark("units_needed", !Number.isInteger(units) || units < 1 || units > 20 ? "Units must be between 1 and 20." : "");
            const locField = document.getElementById("hospital_location") || document.getElementById("location");
            const locId = locField ? locField.id : "hospital_location";
            if (locField) {
                mark(locId, locField.value.trim().length < 3 ? "Please enter the location." : "");
            }
            const phoneField = document.getElementById("contact_phone");
            if (phoneField) {
                const ph = phoneField.value.trim();
                const d = ph.replace(/\D/g, "");
                mark("contact_phone", !ph || !phoneAllowedRegex.test(ph) || d.length < 7 || d.length > 15 ? "Please enter a valid contact number." : "");
            }
            const hospNameField = document.getElementById("hospital_name");
            if (hospNameField) {
                mark("hospital_name", hospNameField.value.trim().length < 3 ? "Please enter the hospital name." : "");
            }
            mark("urgency_level", validUrgency.includes(document.getElementById("urgency_level").value) ? "" : "Please select urgency level.");
            if (!isValid) event.preventDefault();
        });
    }
});
