/**
 * Realistic 3D Google-themed ambient sphere & polyhedron background + 3D card tilt helpers.
 */

export function init3DBackground() {
  const canvas = document.getElementById("bg-3d-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  let width = (canvas.width = window.innerWidth);
  let height = (canvas.height = window.innerHeight);
  let mouseX = 0.5;
  let mouseY = 0.5;

  const palette = [
    { base: "#1A73E8", hi: "#8AB4F8", lo: "#0D47A1" },
    { base: "#EA4335", hi: "#F6AEA9", lo: "#A50E0E" },
    { base: "#FBBC04", hi: "#FDE293", lo: "#C58300" },
    { base: "#34A853", hi: "#81C995", lo: "#0D652D" },
  ];

  const orbs = Array.from({ length: 11 }, (_, i) => {
    const col = palette[i % palette.length];
    return {
      x: Math.random() * width,
      y: Math.random() * height,
      z: 0.35 + Math.random() * 0.65,
      r: 22 + Math.random() * 38,
      vx: (Math.random() - 0.5) * 0.25,
      vy: (Math.random() - 0.5) * 0.25,
      phase: Math.random() * Math.PI * 2,
      col,
    };
  });

  window.addEventListener("resize", () => {
    width = canvas.width = window.innerWidth;
    height = canvas.height = window.innerHeight;
  });

  window.addEventListener("mousemove", (e) => {
    mouseX = e.clientX / Math.max(1, width);
    mouseY = e.clientY / Math.max(1, height);
  });

  function draw() {
    ctx.clearRect(0, 0, width, height);
    const t = performance.now() * 0.001;

    for (const o of orbs) {
      o.x += o.vx;
      o.y += o.vy;
      if (o.x < -80) o.x = width + 80;
      if (o.x > width + 80) o.x = -80;
      if (o.y < -80) o.y = height + 80;
      if (o.y > height + 80) o.y = -80;

      const px = o.x + (mouseX - 0.5) * 45 * o.z;
      const py = o.y + (mouseY - 0.5) * 45 * o.z + Math.sin(t + o.phase) * 8;
      const radius = o.r * (0.65 + o.z * 0.45);

      ctx.save();
      ctx.globalAlpha = 0.22 + o.z * 0.14;
      const grad = ctx.createRadialGradient(
        px - radius * 0.32,
        py - radius * 0.32,
        radius * 0.08,
        px,
        py,
        radius
      );
      grad.addColorStop(0, o.col.hi);
      grad.addColorStop(0.55, o.col.base);
      grad.addColorStop(1, o.col.lo);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(px, py, radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
}

export function bind3DTiltCards(root = document) {
  const cards = root.querySelectorAll(".tilt-3d");
  cards.forEach((card) => {
    if (card.dataset.tiltBound) return;
    card.dataset.tiltBound = "1";
    card.addEventListener("mousemove", (e) => {
      const rect = card.getBoundingClientRect();
      const x = (e.clientX - rect.left) / rect.width - 0.5;
      const y = (e.clientY - rect.top) / rect.height - 0.5;
      card.style.transform = `perspective(900px) rotateX(${(-y * 5).toFixed(2)}deg) rotateY(${(x * 5).toFixed(2)}deg) translateY(-3px)`;
    });
    card.addEventListener("mouseleave", () => {
      card.style.transform = "";
    });
  });
}
