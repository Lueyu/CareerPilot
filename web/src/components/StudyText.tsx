import { useT } from '../i18n';
import {Component, memo, type ReactNode} from 'react';
import StudyMarkdown from './StudyMarkdown';
import './studyRich.css';
import StudyArtifact, {type Artifact,type Evidence} from './StudyArtifacts';

class LocalFallback extends Component<{children:ReactNode; fallback:ReactNode; retryLabel:string},{failed:boolean; retry:number}>{
 state={failed:false,retry:0}; static getDerivedStateFromError(){return {failed:true};}
 render(){return this.state.failed?<div>{this.props.fallback}<button onClick={()=>this.setState(s=>({failed:false,retry:s.retry+1}))}>{this.props.retryLabel}</button></div>:this.props.children;}
}
const DSML_PAIRED_RE = /<[｜|]+DSML[｜|]+[^>]*>[\s\S]*?<\/[｜|]+DSML[｜|]+[^>]*>/g;
const DSML_TRAILING_UNCLOSED_RE = /<[｜|]+DSML(?:[｜|]+[\s\S]*)?$/g;
const DSML_STRAY_TAG_RE = /<\/?[｜|]+DSML[｜|]+[^>]*>/g;

function stripDsmlMarkup(text: string): string {
  if (!text || !/<\/?[｜|]+DSML/.test(text)) return text;
  return text
    .replace(DSML_PAIRED_RE, "")
    .replace(DSML_TRAILING_UNCLOSED_RE, "")
    .replace(DSML_STRAY_TAG_RE, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function StudyText({text,blocks=[],sources=[],streaming=false}:{text:string;blocks?:unknown[]|null;sources?:Evidence[]|null;streaming?:boolean}){
  const t = useT();

 const sanitized=stripDsmlMarkup(text);
 const fence=streaming?/(?:^|\n)```study-blocks\s*(?:\n|$)/.exec(sanitized):null;
 const displayed=fence?sanitized.slice(0,fence.index):sanitized;
 // 流式期间用纯文本渲染, 避免每帧整段 markdown 重解析(卡顿主因); 完成后一次性渲染富文本。
 return <div className="study-prose"><LocalFallback retryLabel={t("study.renderAgain")} fallback={<pre>{displayed}</pre>}>{streaming?<pre className="study-plain-text">{displayed}<span className="study-caret" aria-hidden="true" /></pre>:<StudyMarkdown text={displayed} />}</LocalFallback>
 {fence&&<small role="status">{t("study.receivingDiagram")}</small>}
 {(blocks??[]).map((item,i)=>{const b=item as Artifact;if(!b||typeof b!=='object')return null;const fallback=<p>{String(b.summary??t("study.artifactUnavailable"))}</p>;return <LocalFallback key={`${b.id}-${i}`} fallback={fallback} retryLabel={t("study.renderAgain")}><StudyArtifact b={b} sources={sources??[]}/></LocalFallback>;})}</div>;
}
export default memo(StudyText);
