use ark_bn254::{Bn254, Fq, Fq2, Fr, G1Affine, G2Affine};
use ark_ec::{pairing::Pairing, AffineRepr, CurveGroup};
use ark_ff::{BigInteger, One, PrimeField};
use k256::{AffinePoint, EncodedPoint, ProjectivePoint, Scalar};
use k256::elliptic_curve::{sec1::{FromEncodedPoint, ToEncodedPoint}, PrimeField as KPrimeField};
use napi::{bindgen_prelude::Buffer, Error, Result};
use napi_derive::napi;
use num_bigint::BigUint;

fn error(s: &str) -> Error { Error::from_reason(s.to_owned()) }
fn fq_bytes(x: &Fq) -> Vec<u8> {
    let b = x.into_bigint().to_bytes_be();
    let mut out = vec![0; 32-b.len()]; out.extend(b); out
}
fn fq(b: &[u8]) -> Result<Fq> {
    if b.len()!=32 {return Err(error("Fq encoding length"));}
    let x=Fq::from_be_bytes_mod_order(b);
    if fq_bytes(&x)!=b {return Err(error("noncanonical Fq"));} Ok(x)
}
fn g1(b:&[u8]) -> Result<G1Affine> {
    if b.len()!=64 {return Err(error("G1 encoding length"));}
    if b.iter().all(|x|*x==0) {return Ok(G1Affine::identity());}
    let p=G1Affine::new_unchecked(fq(&b[..32])?,fq(&b[32..])?);
    if !p.is_on_curve() || !p.is_in_correct_subgroup_assuming_on_curve() {return Err(error("invalid G1"));} Ok(p)
}
fn g2(b:&[u8]) -> Result<G2Affine> {
    if b.len()!=128 {return Err(error("G2 encoding length"));}
    if b.iter().all(|x|*x==0) {return Ok(G2Affine::identity());}
    let x=Fq2::new(fq(&b[..32])?,fq(&b[32..64])?);
    let y=Fq2::new(fq(&b[64..96])?,fq(&b[96..])?);
    let p=G2Affine::new_unchecked(x,y);
    if !p.is_on_curve() || !p.is_in_correct_subgroup_assuming_on_curve() {return Err(error("invalid G2"));} Ok(p)
}
fn encode_g1(p:G1Affine)->Vec<u8>{
    if p.infinity {return vec![0;64];}
    [fq_bytes(&p.x),fq_bytes(&p.y)].concat()
}
fn encode_g2(p:G2Affine)->Vec<u8>{
    if p.infinity {return vec![0;128];}
    [fq_bytes(&p.x.c0),fq_bytes(&p.x.c1),fq_bytes(&p.y.c0),fq_bytes(&p.y.c1)].concat()
}

#[napi]
pub fn bn_mul(point: Buffer, scalar: Buffer)->Result<Buffer>{
    if scalar.len()!=32 {return Err(error("scalar encoding length"));}
    let s=Fr::from_be_bytes_mod_order(&scalar);
    let out=match point.len(){
        64=>encode_g1((g1(&point)?*s).into_affine()),
        128=>encode_g2((g2(&point)?*s).into_affine()),
        _=>return Err(error("point encoding length"))
    }; Ok(out.into())
}

#[napi]
pub fn bn_pairing_check(pairs: Buffer)->Result<bool>{
    if pairs.len()%192!=0 {return Err(error("pair list encoding length"));}
    let mut left=Vec::new();let mut right=Vec::new();
    for pair in pairs.chunks_exact(192){left.push(g1(&pair[..64])?);right.push(g2(&pair[64..])?);}
    Ok(Bn254::multi_pairing(left,right).0.is_one())
}

#[napi]
pub fn secp_mul(point: Buffer, scalar: Buffer)->Result<Buffer>{
    if scalar.len()!=32 {return Err(error("scalar encoding length"));}
    let e=EncodedPoint::from_bytes(&point).map_err(|_|error("invalid SEC1"))?;
    let p=Option::<AffinePoint>::from(AffinePoint::from_encoded_point(&e)).ok_or_else(||error("invalid secp256k1 point"))?;
    let mut b=[0u8;32];b.copy_from_slice(&scalar);
    let s=Option::<Scalar>::from(Scalar::from_repr(b.into())).ok_or_else(||error("noncanonical secp scalar"))?;
    let result=(ProjectivePoint::from(p)*s).to_affine().to_encoded_point(false);
    Ok(result.as_bytes().to_vec().into())
}

#[napi]
pub fn mod_pow(base:Buffer, exponent:Buffer, modulus:Buffer)->Result<Buffer>{
    let m=BigUint::from_bytes_be(&modulus);
    if m==BigUint::from(0u8) {return Err(error("zero modulus"));}
    Ok(BigUint::from_bytes_be(&base).modpow(&BigUint::from_bytes_be(&exponent),&m).to_bytes_be().into())
}

mod bp;
