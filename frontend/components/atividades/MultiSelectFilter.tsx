"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search, X } from "lucide-react";

export interface MultiSelectOption {
  value: string;
  label: string;
}

interface MultiSelectFilterProps {
  id: string;
  label: string;
  options: MultiSelectOption[];
  selected: string[];
  placeholder?: string;
  searchable?: boolean;
  onChange: (nextSelected: string[]) => void;
}

export function MultiSelectFilter({
  id,
  label,
  options,
  selected,
  placeholder = "Todos",
  searchable,
  onChange,
}: MultiSelectFilterProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  const showSearch = searchable ?? options.length > 6;

  useEffect(() => {
    if (!open) return;

    const handlePointerDown = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
        setQuery("");
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        setQuery("");
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  const selectedLowerSet = useMemo(
    () => new Set(selected.map((item) => item.toLowerCase())),
    [selected]
  );

  // Mantém visíveis eventuais valores da URL que não estejam na lista dinâmica atual
  const mergedOptions = useMemo<MultiSelectOption[]>(() => {
    const existingLower = new Set(options.map((opt) => opt.value.toLowerCase()));
    const extras = selected
      .filter((val) => !existingLower.has(val.toLowerCase()))
      .map((val) => ({ value: val, label: val }));
    return [...options, ...extras];
  }, [options, selected]);

  const labelByValueLower = useMemo(() => {
    const map = new Map<string, string>();
    for (const opt of mergedOptions) {
      map.set(opt.value.toLowerCase(), opt.label);
    }
    return map;
  }, [mergedOptions]);

  const filteredOptions = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return mergedOptions;
    return mergedOptions.filter((opt) =>
      opt.label.toLowerCase().includes(term)
    );
  }, [mergedOptions, query]);

  const toggleOption = (value: string) => {
    const lower = value.toLowerCase();
    if (selectedLowerSet.has(lower)) {
      onChange(selected.filter((item) => item.toLowerCase() !== lower));
    } else {
      onChange([...selected, value]);
    }
  };

  const handleSelectAll = () => {
    onChange(mergedOptions.map((opt) => opt.value));
  };

  const handleClear = () => {
    onChange([]);
  };

  const triggerSummary = useMemo(() => {
    if (selected.length === 0) return placeholder;
    const firstLabel =
      labelByValueLower.get(selected[0].toLowerCase()) ?? selected[0];
    if (selected.length === 1) return firstLabel;
    return `${firstLabel} +${selected.length - 1}`;
  }, [selected, placeholder, labelByValueLower]);

  const allSelected =
    mergedOptions.length > 0 && selected.length >= mergedOptions.length;

  return (
    <div ref={containerRef} className="relative">
      <button
        id={id}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`${label}: ${triggerSummary}`}
        onClick={() => {
          setOpen((prev) => {
            if (prev) setQuery("");
            return !prev;
          });
        }}
        className={`w-full flex items-center justify-between gap-2 font-sans text-[13px] font-medium py-2 px-3 rounded-lg border bg-bg/35 text-ink outline-none cursor-pointer transition-colors ${
          open
            ? "border-teal ring-2 ring-teal/15"
            : selected.length > 0
              ? "border-teal/55 hover:border-teal"
              : "border-line hover:border-line/80"
        }`}
      >
        <span
          className={`truncate text-left ${
            selected.length === 0 ? "text-ink-soft" : "text-ink"
          }`}
        >
          {triggerSummary}
        </span>

        <span className="flex items-center gap-1.5 shrink-0">
          {selected.length > 0 && (
            <span className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full bg-teal/15 text-teal text-[11px] font-bold">
              {selected.length}
            </span>
          )}
          <ChevronDown
            className={`w-4 h-4 text-ink-soft transition-transform duration-150 ${
              open ? "rotate-180 text-teal" : ""
            }`}
          />
        </span>
      </button>

      {open && (
        <div
          role="listbox"
          aria-multiselectable="true"
          aria-label={`Opções de ${label}`}
          className="absolute left-0 right-0 z-40 mt-1.5 rounded-lg border border-line bg-panel shadow-xl overflow-hidden animate-[fadeIn_0.12s_ease-out]"
        >
          {showSearch && (
            <div className="p-2 border-b border-line/40">
              <div className="relative flex items-center">
                <Search className="w-3.5 h-3.5 text-ink-soft absolute left-2.5 pointer-events-none" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filtrar opções..."
                  autoFocus
                  className="w-full font-sans text-[12px] py-1.5 pl-8 pr-7 rounded-md border border-line bg-bg/40 text-ink outline-none focus:border-teal"
                />
                {query && (
                  <button
                    type="button"
                    onClick={() => setQuery("")}
                    aria-label="Limpar busca de opções"
                    className="absolute right-1.5 p-0.5 text-ink-soft hover:text-ink cursor-pointer"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>
          )}

          <div className="max-h-56 overflow-y-auto p-1.5 flex flex-col gap-0.5">
            {filteredOptions.length === 0 ? (
              <div className="py-4 px-2 text-center text-[12px] text-ink-soft">
                Nenhuma opção encontrada.
              </div>
            ) : (
              filteredOptions.map((opt) => {
                const isSelected = selectedLowerSet.has(
                  opt.value.toLowerCase()
                );
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => toggleOption(opt.value)}
                    className={`w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-left text-[12.5px] transition-colors cursor-pointer ${
                      isSelected
                        ? "bg-teal/12 text-ink font-semibold"
                        : "text-ink-soft hover:bg-line/15 hover:text-ink"
                    }`}
                  >
                    <span
                      className={`w-4 h-4 rounded border flex items-center justify-center shrink-0 transition-colors ${
                        isSelected
                          ? "bg-teal border-teal text-white"
                          : "border-line bg-bg/40"
                      }`}
                    >
                      {isSelected && <Check className="w-3 h-3 stroke-[2.5]" />}
                    </span>
                    <span className="truncate">{opt.label}</span>
                  </button>
                );
              })
            )}
          </div>

          {mergedOptions.length > 0 && (
            <div className="flex items-center justify-between gap-2 px-2.5 py-2 border-t border-line/40 bg-bg/25 text-[11.5px]">
              <button
                type="button"
                onClick={allSelected ? handleClear : handleSelectAll}
                className="font-semibold text-teal hover:text-teal/80 cursor-pointer"
              >
                {allSelected ? "Desmarcar todos" : "Selecionar todos"}
              </button>
              {selected.length > 0 && (
                <button
                  type="button"
                  onClick={handleClear}
                  className="font-semibold text-ink-soft hover:text-ink cursor-pointer"
                >
                  Limpar ({selected.length})
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
