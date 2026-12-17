import { useEffect, useState } from 'react';
import { Store } from 'lucide-react';
import { getAuthToken } from '../../services/api';

interface ProtectedImageProps {
  src: string | null | undefined;
  alt: string;
  className?: string;
  placeholderLabel?: string;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

export function ProtectedImage({
  src,
  alt,
  className = 'h-full w-full object-cover',
  placeholderLabel = 'No verified photo',
}: ProtectedImageProps) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!src) {
      setObjectUrl(null);
      setFailed(false);
      return;
    }

    let active = true;
    let createdUrl: string | null = null;
    const token = getAuthToken();
    const headers: HeadersInit = token ? { Authorization: `Bearer ${token}` } : {};

    fetch(`${API_BASE}${src}`, { headers, credentials: 'include' })
      .then((resp) => {
        if (!resp.ok) throw new Error('Image unavailable');
        return resp.blob();
      })
      .then((blob) => {
        if (!active) return;
        createdUrl = URL.createObjectURL(blob);
        setObjectUrl(createdUrl);
        setFailed(false);
      })
      .catch(() => {
        if (active) setFailed(true);
      });

    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [src]);

  if (!src || failed || !objectUrl) {
    return (
      <div className="flex h-full w-full flex-col items-center justify-center bg-[#F5F6FC] text-[#7C849E]">
        <Store className="h-5 w-5 opacity-70" />
        <span className="mt-1 text-[10px] font-medium">{placeholderLabel}</span>
      </div>
    );
  }

  return <img src={objectUrl} alt={alt} className={className} />;
}
