
function Avatar({ src, name, size = 72 }) {
  if (src) {
    return (
      <img
        src={src}
        alt={name}
        className="rounded-full object-cover"
        style={{ width: size, height: size }}
      />
    );
  }
  // fallback initials
  const initials = (name || "").split(" ").map(n => n[0]).slice(0,2).join("").toUpperCase();
  return (
    <div
      className="rounded-full bg-gray-200 flex items-center justify-center text-lg font-semibold text-gray-700"
      style={{ width: size, height: size }}
    >
      {initials}
    </div>
  );
}

export default Avatar