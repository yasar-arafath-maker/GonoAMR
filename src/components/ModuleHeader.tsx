import type { CapabilityTier } from '../types/amr';

interface ModuleHeaderProps {
  title: string;
  description: string;
  capabilityTier: CapabilityTier;
  capabilityDetail: string;
}

const TIER_LABEL: Record<CapabilityTier, { text: string; color: string }> = {
  functional: { text: 'Functional in browser', color: 'text-[#067647]' },
  hybrid: { text: 'Preview active · Enhanced by Python backend', color: 'text-[#0B5C6E]' },
  backend_required: { text: 'Config functional · Training requires Python backend', color: 'text-[#B54708]' },
};

export function ModuleHeader({ title, description, capabilityTier, capabilityDetail }: ModuleHeaderProps) {
  const tier = TIER_LABEL[capabilityTier];
  return (
    <div className="pb-5 border-b border-[#D8E0E8]">
      <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-x-2 gap-y-0.5 text-[12px] font-medium text-[#526071] mb-1.5">
        <span className={tier.color}>{tier.text}</span>
        <span aria-hidden="true" className="hidden sm:inline">·</span>
        <span>{capabilityDetail}</span>
      </div>
      <h1 className="text-[26px] md:text-[30px] font-semibold tracking-tight text-[#0F172A] leading-tight">
        {title}
      </h1>
      <p className="mt-1.5 text-[14.5px] leading-relaxed text-[#334155] max-w-3xl">{description}</p>
    </div>
  );
}
