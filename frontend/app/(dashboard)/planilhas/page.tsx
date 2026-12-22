"use client";

import React from "react";
import Link from "next/link";
import { useAuth } from "@/contexts/AuthContext";
import { usePlanilhasData } from "@/hooks/usePlanilhasData";
import { UploadSection } from "@/components/planilhas/UploadSection";
import { ProjectsTable } from "@/components/planilhas/ProjectsTable";
import { AlertTriangle, RefreshCw, ShieldAlert } from "lucide-react";

export default function PlanilhasPage() {
  const { user, isLoading: authLoading } = useAuth();
  const canAccess = user?.role === "admin" || user?.role === "coordenador";
  const canDeleteProjects = user?.role === "admin";

  const {
    projects,
    loading,
    error,
    uploading,
    uploadError,
    uploadSuccess,
    syncStatus,
    cooldownRemaining,
    setUploadError,
    setUploadSuccess,
    loadData,
    handleSync,
    handleDelete,
  } = usePlanilhasData(canAccess);

  if (authLoading) {
    return null;
  }

  if (!canAccess) {
    return (
      <div className="flex flex-col items-center justify-center py-16 px-4 max-w-lg mx-auto text-center gap-4 animate-[fadeIn_0.2s_ease-out]">
        <div className="w-16 h-16 rounded-full bg-rose-500/10 text-rose-500 flex items-center justify-center mb-2">
          <ShieldAlert className="w-8 h-8" />
        </div>
        <h2 className="font-display font-bold text-[20px] text-ink leading-tight">
          Acesso Restrito
        </h2>
        <p className="text-[13px] text-ink-soft leading-normal">
          Apenas administradores e coordenadores podem acessar a sincronização de planilhas.
        </p>
        <Link
          href="/atividades"
          className="font-sans text-[13px] font-semibold text-white bg-teal rounded-lg py-2 px-4 hover:bg-teal/90 transition-colors"
        >
          Ir para Atividades
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      {/* Upload and feedback section */}
      <UploadSection
        uploading={uploading}
        uploadError={uploadError}
        uploadSuccess={uploadSuccess}
        syncStatus={syncStatus}
        cooldownRemaining={cooldownRemaining}
        setUploadError={setUploadError}
        setUploadSuccess={setUploadSuccess}
        handleSync={handleSync}
      />

      {/* Erro de carregamento geral */}
      {error && !loading && (
        <div className="flex flex-col items-center justify-center gap-4 py-10">
          <AlertTriangle className="w-10 h-10 text-rose-500" />
          <p className="text-[14px] text-ink-soft text-center max-w-md">
            Não foi possível carregar os projetos importados.
            <br />
            <span className="text-[12px] text-ink-soft/70">{error}</span>
          </p>
          <button
            onClick={loadData}
            className="flex items-center gap-2 font-sans text-[13px] font-semibold text-white bg-teal rounded-lg py-2 px-4 cursor-pointer hover:bg-teal/90 active:scale-[0.98] transition-all duration-150 shadow-sm"
          >
            <RefreshCw className="w-4 h-4" /> Tentar novamente
          </button>
        </div>
      )}

      {/* Tabela de projetos importados */}
      <ProjectsTable
        loading={loading}
        projects={projects}
        canDelete={canDeleteProjects}
        handleDelete={handleDelete}
      />
    </div>
  );
}
