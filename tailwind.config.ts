import type {Config} from 'tailwindcss';
export default {darkMode:'class',content:['./app/**/*.{ts,tsx}','./components/**/*.{ts,tsx}'],theme:{extend:{colors:{ink:'#172033',brand:'#157a6e',line:'#e6e9ef'},borderRadius:{sm:'6px',md:'8px'}}},plugins:[]} satisfies Config;
