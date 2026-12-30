(function () {
    const canvas = document.getElementById("particleCanvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const isLogin = canvas.dataset.mode === "login";
    let w, h, particles = [];
    const mouse = { x: null, y: null };

    function resize() {
        w = canvas.width = window.innerWidth;
        h = canvas.height = window.innerHeight;
    }
    window.addEventListener("resize", resize);
    resize();

    if (isLogin) {
        window.addEventListener("mousemove", e => { mouse.x = e.clientX; mouse.y = e.clientY; });
        window.addEventListener("mouseleave", () => { mouse.x = null; mouse.y = null; });
    }

    const count = isLogin ? 60 : 45;
    for (let i = 0; i < count; i++) {
        particles.push({
            x: Math.random() * w,
            y: Math.random() * h,
            vx: (Math.random() - 0.5) * (isLogin ? 0.7 : 0.5),
            vy: (Math.random() - 0.5) * (isLogin ? 0.7 : 0.5),
            r: isLogin ? (Math.random() * 2 + 1.2) : 1.8
        });
    }

    function animate() {
        ctx.clearRect(0, 0, w, h);
        for (let i = 0; i < particles.length; i++) {
            const p = particles[i];
            p.x += p.vx;
            p.y += p.vy;
            if (p.x < 0 || p.x > w) p.vx *= -1;
            if (p.y < 0 || p.y > h) p.vy *= -1;

            ctx.beginPath();
            ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
            ctx.fillStyle = isLogin ? "rgba(56, 189, 248, 0.75)" : "rgba(37, 99, 235, 0.22)";
            ctx.fill();

            const maxDist = isLogin ? 145 : 140;
            for (let j = i + 1; j < particles.length; j++) {
                const p2 = particles[j];
                const dist = Math.hypot(p.x - p2.x, p.y - p2.y);
                if (dist < maxDist) {
                    ctx.beginPath();
                    ctx.strokeStyle = isLogin
                        ? `rgba(56, 189, 248, ${0.28 * (1 - dist / 145)})`
                        : `rgba(37, 99, 235, ${0.14 * (1 - dist / 140)})`;
                    ctx.lineWidth = 1;
                    ctx.moveTo(p.x, p.y);
                    ctx.lineTo(p2.x, p2.y);
                    ctx.stroke();
                }
            }

            if (isLogin && mouse.x !== null) {
                const dist = Math.hypot(p.x - mouse.x, p.y - mouse.y);
                if (dist < 165) {
                    ctx.beginPath();
                    ctx.strokeStyle = `rgba(103, 232, 249, ${0.45 * (1 - dist / 165)})`;
                    ctx.lineWidth = 1.2;
                    ctx.moveTo(p.x, p.y);
                    ctx.lineTo(mouse.x, mouse.y);
                    ctx.stroke();
                }
            }
        }
        requestAnimationFrame(animate);
    }
    animate();
})();