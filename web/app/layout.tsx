import './globals.css';
import type {Metadata} from 'next';
export const metadata:Metadata={title:'ApplyPilot',description:'Job discovery and application operations'};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="en"><body>{children}</body></html>}
