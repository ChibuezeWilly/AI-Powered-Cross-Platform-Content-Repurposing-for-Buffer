import Image from "next/image";

export default function LoadingScreen() {
  return (
    <main className="loading-screen" aria-label="Buffer">
      <Image className="loading-logo" src="/buffer-logo.png" alt="Buffer" width={88} height={88} priority />
    </main>
  );
}
