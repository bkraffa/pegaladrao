import Link from 'next/link'
import { Github, ExternalLink } from 'lucide-react'

export function Footer() {
  return (
    <footer className="bg-gray-900 text-gray-300">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-8">
          {/* About */}
          <div className="col-span-1 md:col-span-2">
            <div className="flex items-center gap-2 mb-4">
              <span className="text-2xl">🔍</span>
              <span className="text-xl font-bold text-white">PegaLadrão</span>
            </div>
            <p className="text-sm mb-4">
              Sistema open source de rastreamento e análise de emendas parlamentares
              brasileiras para identificar indícios de fraude e corrupção.
            </p>
            <a
              href="https://github.com/pegaladrao/pegaladrao"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 text-sm hover:text-white"
            >
              <Github className="w-4 h-4" />
              Ver código no GitHub
            </a>
          </div>

          {/* Links */}
          <div>
            <h3 className="text-white font-semibold mb-4">Navegação</h3>
            <ul className="space-y-2 text-sm">
              <li>
                <Link href="/" className="hover:text-white">Início</Link>
              </li>
              <li>
                <Link href="/busca" className="hover:text-white">Buscar</Link>
              </li>
              <li>
                <Link href="/ranking" className="hover:text-white">Ranking</Link>
              </li>
              <li>
                <Link href="/grafo" className="hover:text-white">Mapa de Conexões</Link>
              </li>
            </ul>
          </div>

          {/* Fontes */}
          <div>
            <h3 className="text-white font-semibold mb-4">Fontes de Dados</h3>
            <ul className="space-y-2 text-sm">
              <li>
                <a
                  href="https://portaldatransparencia.gov.br"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-white inline-flex items-center gap-1"
                >
                  Portal da Transparência
                  <ExternalLink className="w-3 h-3" />
                </a>
              </li>
              <li>
                <a
                  href="https://dadosabertos.camara.leg.br"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-white inline-flex items-center gap-1"
                >
                  Câmara dos Deputados
                  <ExternalLink className="w-3 h-3" />
                </a>
              </li>
              <li>
                <a
                  href="https://dadosabertos.tse.jus.br"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-white inline-flex items-center gap-1"
                >
                  TSE
                  <ExternalLink className="w-3 h-3" />
                </a>
              </li>
              <li>
                <a
                  href="https://dados.gov.br"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-white inline-flex items-center gap-1"
                >
                  Receita Federal (CNPJ)
                  <ExternalLink className="w-3 h-3" />
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="border-t border-gray-800 mt-8 pt-8 text-sm text-center">
          <p>
            Dados públicos processados automaticamente. Este projeto não faz acusações -
            apenas apresenta dados e análises estatísticas para escrutínio público.
          </p>
          <p className="mt-2">
            Licença MIT - {new Date().getFullYear()}
          </p>
        </div>
      </div>
    </footer>
  )
}
