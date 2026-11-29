//! Experimental BN254 adaptation of distributed-lab/bp-pp, with multiplicities
//! committed before the reciprocal challenge and bound as a second circuit input.
use super::{error,g1};
use ark_bn254::{Fr,Fq,G1Affine,G1Projective};
use ark_ec::{AffineRepr,CurveGroup};
use ark_ff::{PrimeField,Field,BigInteger,Zero};
use ark_serialize::{CanonicalDeserialize,CanonicalSerialize};
use bp_pp_bn254::{range_proof::{u64_proof::U64RangeProofProtocol,reciprocal::Proof},circuit};
use napi::{bindgen_prelude::Buffer,Result};
use napi_derive::napi;
use rand::rngs::OsRng;
use merlin::Transcript;
use sha2::{Digest,Sha256};
use std::sync::OnceLock;

fn generators()-> &'static (Vec<G1Projective>,Vec<G1Projective>){
 static GEN:OnceLock<(Vec<G1Projective>,Vec<G1Projective>)>=OnceLock::new();
 GEN.get_or_init(||{
  let derive=|label:&[u8],i:u32|->G1Projective{
   for counter in 0u32..{
    let mut h=Sha256::new();h.update(b"UnlinkPCN/BPPP/BN254/generators/v1");h.update(label);h.update(i.to_be_bytes());h.update(counter.to_be_bytes());
    let digest=h.finalize();let x=Fq::from_be_bytes_mod_order(&digest);
    if x.into_bigint().to_bytes_be()!=digest.as_slice(){continue;}
    if let Some(mut y)=(x*x*x+Fq::from(3u64)).sqrt(){if y.into_bigint().is_odd(){y=-y;}let p=G1Affine::new_unchecked(x,y);assert!(p.is_in_correct_subgroup_assuming_on_curve());return p.into_group();}
   } unreachable!()
  };
  ((0..16).map(|i|derive(b"g",i)).collect(),(0..32).map(|i|derive(b"h",i)).collect())
 })
}
fn protocol(b:&[u8],r:&[u8])->Result<U64RangeProofProtocol>{
 let g=g1(b)?;let blind=g1(r)?;if g.is_zero()||blind.is_zero()||g==blind||g==-blind{return Err(error("invalid commitment generators"));}
 let (gv,hv)=generators();let mut h=hv.clone();h[0]=blind.into_group();
 Ok(U64RangeProofProtocol{g:g.into_group(),g_vec:gv.clone(),h_vec:h})
}
fn scalar(b:&[u8])->Result<Fr>{
 if b.len()!=32{return Err(error("scalar length"));}let s=Fr::from_be_bytes_mod_order(b);
 if s.into_bigint().to_bytes_be()!=b{return Err(error("noncanonical scalar"));}Ok(s)
}
fn transcript(p:&U64RangeProofProtocol,scope:&[u8])->Transcript{
 let mut t=Transcript::new(b"UnlinkPCN/BPPP/BN254/u64/v1");t.append_message(b"payment-context-and-side",scope);
 bp_pp_bn254::transcript::app_point(b"value-base",&p.g,&mut t);
 for g in &p.g_vec {bp_pp_bn254::transcript::app_point(b"g-vector",g,&mut t);}
 for h in &p.h_vec {bp_pp_bn254::transcript::app_point(b"h-vector",h,&mut t);}
 t
}
fn serialize(p:&Proof)->Vec<u8>{
 let c=&p.circuit_proof;assert_eq!((c.r.len(),c.x.len(),c.l.len(),c.n.len()),(4,4,2,1));
 let mut out=vec![1u8];
 for pt in [&p.multiplicities,&p.digits,&p.r,&c.c_l,&c.c_r,&c.c_o,&c.c_s].into_iter().chain(c.r.iter()).chain(c.x.iter()){
  pt.into_affine().serialize_compressed(&mut out).unwrap();
 }
 for s in c.l.iter().chain(c.n.iter()){s.serialize_compressed(&mut out).unwrap();}out
}
fn deserialize(bytes:&[u8])->Result<Proof>{
 if bytes.len()!=577||bytes[0]!=1{return Err(error("BP++ proof size/version"));}
 let mut reader=&bytes[1..];let mut pts=Vec::new();for _ in 0..15{pts.push(G1Affine::deserialize_compressed(&mut reader).map_err(|_|error("invalid BP++ point"))?.into_group());}
 let mut ss=Vec::new();for _ in 0..3{ss.push(Fr::deserialize_compressed(&mut reader).map_err(|_|error("invalid BP++ scalar"))?);}
 if !reader.is_empty(){return Err(error("trailing proof bytes"));}
 Ok(Proof{multiplicities:pts[0],digits:pts[1],r:pts[2],circuit_proof:circuit::Proof{c_l:pts[3],c_r:pts[4],c_o:pts[5],c_s:pts[6],r:pts[7..11].to_vec(),x:pts[11..15].to_vec(),l:ss[..2].to_vec(),n:ss[2..].to_vec()}})
}
#[napi]
pub fn bp_prove(value:Buffer,opening:Buffer,b:Buffer,r:Buffer,scope:Buffer)->Result<Buffer>{
 if value.len()!=8{return Err(error("u64 value required"));}let mut v=[0u8;8];v.copy_from_slice(&value);
 let p=protocol(&b,&r)?;let proof=p.prove(u64::from_be_bytes(v),&scalar(&opening)?,&mut transcript(&p,&scope),&mut OsRng);
 Ok(serialize(&proof).into())
}
#[napi]
pub fn bp_verify(commitment:Buffer,proof:Buffer,b:Buffer,r:Buffer,scope:Buffer)->Result<bool>{
 let p=protocol(&b,&r)?;let pr=deserialize(&proof)?;
 Ok(p.verify(&g1(&commitment)?.into_group(),pr,&mut transcript(&p,&scope)))
}
