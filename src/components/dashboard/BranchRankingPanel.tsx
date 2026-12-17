import { useEffect, useState } from 'react';
import { Award, ArrowUpRight, Lock, MapPin, ShieldCheck, Store } from 'lucide-react';
import { fetchBranchRankingsApi } from '../../services/api';
import { DateRangeKey } from '../../types/retail';
import { BranchRankingItem } from '../../types/verification';
import { ProtectedImage } from '../common/ProtectedImage';

interface BranchRankingPanelProps {
  dateRange: DateRangeKey;
  selectedBranchId?: string;
  onSelectBranch?: (branchId: string) => void;
  title?: string;
  subtitle?: string;
}

export function BranchRankingPanel({
  dateRange,
  selectedBranchId,
  onSelectBranch,
  title = 'Branch Standings',
  subtitle = 'Ranked store locations across your verified retail network',
}: BranchRankingPanelProps) {
  const [items, setItems] = useState<BranchRankingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchBranchRankingsApi(dateRange)
      .then((res) => {
        if (!active) return;
        setItems(res.items);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to load branch standings');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [dateRange]);

  const getRankBadgeStyle = (rank: number) => {
    if (rank === 1) {
      return 'bg-[#6655E8] text-white shadow-[0_6px_16px_rgba(102,85,232,0.45)]';
    }
    if (rank === 2) {
      return 'bg-[#0B1020] text-[#A99BFF] border border-[#6655E8]/40';
    }
    if (rank === 3) {
      return 'bg-[#151C30] text-white border border-[#2C3658]';
    }
    return 'bg-[#F5F6FC] text-[#0B1020] border border-[#E2E6F3]';
  };

  return (
    <section className="rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-[0_8px_28px_-16px_rgba(11,16,32,0.14)]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Award className="h-4 w-4 text-[#6655E8]" />
            <h2 className="text-[15px] font-semibold tracking-tight text-[#0B1020]">
              {title}
            </h2>
          </div>
          <p className="mt-0.5 text-[12px] text-[#7C849E]">{subtitle}</p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F6FC] px-3 py-1 text-[11px] font-medium text-[#7C849E] border border-[#E4E7F2]">
          <ShieldCheck className="h-3.5 w-3.5 text-[#6655E8]" />
          {items.length} Store{items.length === 1 ? '' : 's'} Ranked
        </span>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-[12px] text-rose-700">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((slot) => (
            <div
              key={slot}
              className="h-52 animate-pulse rounded-2xl border border-[#ECEEF6] bg-[#F5F6FC]"
            />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[#D8DCF0] bg-[#F5F6FC] px-6 py-10 text-center">
          <Store className="mx-auto h-8 w-8 text-[#7C849E]" />
          <div className="mt-2 text-[13px] font-semibold text-[#0B1020]">
            No verified branches ranked yet
          </div>
          <div className="mt-1 text-[12px] text-[#7C849E]">
            Branch standings will appear here once store locations are verified and active.
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {items.map((item) => {
            const isSelected = selectedBranchId === item.branch_id;
            const clickable = item.can_open_details && typeof onSelectBranch === 'function';

            return (
              <div
                key={item.branch_id}
                onClick={() => {
                  if (clickable) onSelectBranch(item.branch_id);
                }}
                role={clickable ? 'button' : undefined}
                tabIndex={clickable ? 0 : undefined}
                onKeyDown={(e) => {
                  if (clickable && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    onSelectBranch(item.branch_id);
                  }
                }}
                className={`group overflow-hidden rounded-2xl border transition-all duration-150 ${
                  isSelected
                    ? 'border-[#6655E8] bg-[#FAF9FF] ring-2 ring-[#6655E8]/20'
                    : 'border-[#E4E7F2] bg-white hover:border-[#A99BFF]'
                } ${clickable ? 'cursor-pointer hover:-translate-y-0.5 hover:shadow-[0_14px_30px_-18px_rgba(102,85,232,0.45)]' : ''}`}
              >
                {/* Storefront Photo or Neutral Placeholder */}
                <div className="relative h-36 w-full overflow-hidden bg-[#F5F6FC]">
                  {item.photo_url ? (
                    <ProtectedImage
                      src={item.photo_url}
                      alt={`${item.name} storefront`}
                      className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                      placeholderLabel={item.name}
                    />
                  ) : (
                    <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-br from-[#F5F6FC] to-[#EAEDFB] text-[#7C849E]">
                      <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white/90 text-[#6655E8] shadow-xs border border-[#E4E7F2]">
                        <Store className="h-5 w-5" />
                      </div>
                      <span className="mt-2 text-[11px] font-medium text-[#7C849E]">
                        Storefront verified on record
                      </span>
                    </div>
                  )}

                  {/* Rank Badge */}
                  <div
                    className={`absolute left-3 top-3 inline-flex h-8 min-w-[36px] items-center justify-center rounded-xl px-2.5 text-[12px] font-bold tracking-tight ${getRankBadgeStyle(
                      item.rank
                    )}`}
                  >
                    #{item.rank}
                  </div>

                  {/* Verified pill */}
                  {item.verification_status === 'Approved' && (
                    <div className="absolute right-3 top-3 inline-flex items-center gap-1 rounded-full bg-[#0B1020]/80 px-2.5 py-1 text-[10px] font-semibold text-[#A99BFF] backdrop-blur-xs">
                      <ShieldCheck className="h-3 w-3 text-[#A99BFF]" />
                      Verified
                    </div>
                  )}
                </div>

                {/* Branch Identity Only — No Financial Numbers */}
                <div className="p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="truncate text-[14px] font-semibold text-[#0B1020]">
                        {item.name}
                      </h3>
                      <div className="mt-1 flex items-center gap-1.5 text-[12px] text-[#7C849E]">
                        <MapPin className="h-3.5 w-3.5 shrink-0 text-[#6655E8]" />
                        <span className="truncate">
                          {item.city}
                          {item.region ? `, ${item.region}` : ''}
                        </span>
                      </div>
                    </div>

                    {clickable ? (
                      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#F5F6FC] text-[#6655E8] group-hover:bg-[#6655E8] group-hover:text-white transition-colors">
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </span>
                    ) : (
                      <span
                        title="Operational details restricted to assigned branch"
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#F5F6FC] text-[#7C849E]"
                      >
                        <Lock className="h-3.5 w-3.5" />
                      </span>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
